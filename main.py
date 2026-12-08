import asyncio
import time
import uuid
from pathlib import Path
from typing import List, Literal, Optional, Union

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from config.settings import settings
from exceptions.custom_exceptions import (
    AnalysisError,
    InvalidURLError,
    ProviderError,
    ServiceUnavailableError,
)
from logger import logger
from models.analysis import AnalyzeResponse, SCHEMA_REGISTRY, missing_invoice_fields
from models.schemas import (
    BatchOCRResponse,
    ErrorResponse,
    OCRResponse,
    PageResult,
    PDFOCRResponse,
    URLOCRRequest,
)
from services.analysis_service import AnalysisService
from services.invoice_evidence import find_invoice_evidence
from services.ocr_service import OCRService, PDFResult
from utils import metrics
from utils.auth import require_api_key, usage_snapshot
from utils.processing import extract_image_metadata, preprocess_text
from request_context import request_id_var
from utils.url_fetcher import fetch_image
from utils.validators import FileValidator

app = FastAPI(
    title=settings.APP_TITLE,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION
)

ocr_service = OCRService()
analysis_service = AnalysisService()

# Extraction endpoints live on a router mounted twice: /v1 (canonical, shown
# in /docs) and unversioned (back-compat alias, hidden from the schema).
router = APIRouter()

# With REDIS_URL set, rate-limit counters are shared across instances —
# otherwise each instance enforces its own copy of the limit.
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=settings.REDIS_URL or "memory://",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

if settings.allowed_origins_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def body_size_guard(request: Request, call_next):
    """Reject oversized requests by Content-Length before parsing the body."""
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit():
        if int(content_length) > settings.MAX_REQUEST_BODY_MB * 1024 * 1024:
            return JSONResponse(
                status_code=413,
                content={
                    "detail": {
                        "success": False,
                        "error_message": (
                            f"Request body exceeds {settings.MAX_REQUEST_BODY_MB}MB limit."
                        ),
                        "error_code": "REQUEST_TOO_LARGE",
                    }
                },
            )
    return await call_next(request)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    """Assign a request ID (for log correlation) and record metrics."""
    request_id = uuid.uuid4().hex[:12]
    request_id_var.set(request_id)
    start = time.time()
    response = await call_next(request)
    duration_ms = (time.time() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    metrics.record_request(request.url.path, response.status_code, duration_ms)
    return response


@app.middleware("http")
async def protect_pilot_uploads(request: Request, call_next):
    if not settings.PRIVATE_PILOT:
        return await call_next(request)

    path = request.url.path.rstrip("/")
    if path in {"/v1/extract-text/url", "/extract-text/url"}:
        return JSONResponse(status_code=404, content={"detail": "URL intake is disabled."})
    if request.method == "POST" or path == "/metrics":
        if request.headers.get("X-API-Key") not in settings.api_key_set:
            return JSONResponse(
                status_code=401,
                content={"detail": {
                    "success": False,
                    "error_code": "UNAUTHORIZED",
                    "error_message": "Enter a valid API key and try again.",
                }},
                headers={"Cache-Control": "no-store"},
            )
    response = await call_next(request)
    if request.method == "POST" or path == "/metrics":
        response.headers["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _build_message(text: str, confidence: float) -> str:
    if not text:
        return "No text detected in the image. The image may not contain readable text."
    if confidence < settings.LOW_CONFIDENCE_THRESHOLD:
        return "Low confidence detection. Text extraction may be inaccurate due to image quality."
    return "Text extracted successfully."


def _sanitize_for_json(value, _depth: int = 0):
    """EXIF values can be bytes/rationals/nested structures; make them JSON-safe."""
    if _depth > 4:
        return str(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:200]
    if isinstance(value, (list, tuple)):
        return [_sanitize_for_json(v, _depth + 1) for v in value[:50]]
    if isinstance(value, dict):
        return {str(k): _sanitize_for_json(v, _depth + 1) for k, v in list(value.items())[:50]}
    return str(value)[:200]


def _build_metadata(image_content: bytes, filename: Optional[str], include_gps: bool) -> dict:
    metadata = extract_image_metadata(image_content, filename)
    if not include_gps:
        # GPS EXIF is a privacy footgun: don't echo uploader location back
        # to whoever holds the response unless explicitly requested.
        metadata.pop("gps", None)
        exif = metadata.get("exif")
        if isinstance(exif, dict):
            exif.pop("GPSInfo", None)
    return _sanitize_for_json(metadata)


def _parse_languages(languages: Optional[str]) -> Optional[List[str]]:
    if not languages:
        return None
    parsed = [lang.strip() for lang in languages.split(",") if lang.strip()]
    return parsed or None


async def _run_ocr(
    image_content: bytes,
    filename: Optional[str],
    *,
    clean: bool,
    ascii_only: bool,
    include_metadata: bool,
    include_gps: bool,
    detail: str,
    languages: Optional[str],
    mode: str,
) -> OCRResponse:
    """Run OCR on validated image bytes and build the response model."""
    result = await ocr_service.extract_text(
        image_content,
        languages=_parse_languages(languages),
        mode=mode,
        include_blocks=(detail == "blocks"),
    )

    text = result.text
    if clean and text:
        text = preprocess_text(text, ascii_only=ascii_only)

    logger.info(
        f"Text extraction successful. Length: {len(text)} chars, "
        f"Confidence: {result.confidence:.2f}, Time: {result.processing_time_ms}ms, "
        f"Cache hit: {result.cache_hit}"
    )

    return OCRResponse(
        success=True,
        text=text,
        confidence=result.confidence,
        processing_time_ms=result.processing_time_ms,
        message=_build_message(text, result.confidence),
        filename=filename,
        detected_language=result.detected_language,
        blocks=result.blocks,
        metadata=_build_metadata(image_content, filename, include_gps) if include_metadata else None,
    )


def _service_unavailable_exception() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail=ErrorResponse(
            success=False,
            error_message="OCR service temporarily unavailable. Please try again in a few moments.",
            error_code="SERVICE_UNAVAILABLE"
        ).model_dump()
    )


def _internal_error_exception() -> HTTPException:
    return HTTPException(
        status_code=500,
        detail=ErrorResponse(
            success=False,
            error_message="Internal server error during OCR processing",
            error_code="INTERNAL_ERROR"
        ).model_dump()
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/")
async def root():
    """
    Basic health check endpoint
    """
    return {
        "status": "healthy",
        "service": settings.APP_TITLE,
        "version": settings.APP_VERSION
    }


@app.get("/metrics")
async def get_metrics():
    """
    In-process metrics: request counts, latency, cache hit rate, per-key usage.
    Per-instance and reset on restart.
    """
    data = metrics.snapshot()
    if not settings.PRIVATE_PILOT:
        data["api_key_usage"] = usage_snapshot()
    return data


@router.post(
    "/extract-text",
    response_model=OCRResponse,
    response_model_exclude_none=True,
    responses={
        "400": {"model": ErrorResponse, "description": "Invalid file"},
        "401": {"model": ErrorResponse, "description": "Missing or invalid API key"},
        "413": {"model": ErrorResponse, "description": "File too large"},
        "429": {"description": "Too many requests - rate limit exceeded"},
        "503": {"model": ErrorResponse, "description": "Service Unavailable"},
        "500": {"model": ErrorResponse, "description": "Internal server error"}
    }
)
@limiter.limit(settings.RATE_LIMIT)
async def extract_text(
    request: Request,
    image: UploadFile = File(...),
    clean: bool = Query(False, description="Apply text cleanup (Unicode fixes, de-hyphenation, whitespace normalization)"),
    ascii_only: bool = Query(False, description="With clean=true, transliterate output to ASCII"),
    include_metadata: bool = Query(False, description="Include image metadata (format, dimensions, EXIF) in the response"),
    include_gps: bool = Query(False, description="With include_metadata=true, include GPS EXIF data (off by default for privacy)"),
    detail: Literal["text", "blocks"] = Query("text", description="'blocks' adds per-block text, confidence and bounding boxes"),
    languages: Optional[str] = Query(None, description="Comma-separated language hints, e.g. 'en,bn'"),
    mode: Literal["document", "sparse"] = Query("document", description="'document' for dense text, 'sparse' for signs/photos"),
    api_key: str = Depends(require_api_key),
):
    """
    Extract text from an uploaded image.

    Rate limited per IP. Requires X-API-Key header if API keys are configured.
    """
    logger.info("Received image OCR request")

    try:
        image_content = await FileValidator.validate_file(image)
        logger.debug(f"Image validation successful. Size: {len(image_content)} bytes")

        return await _run_ocr(
            image_content, image.filename,
            clean=clean, ascii_only=ascii_only,
            include_metadata=include_metadata, include_gps=include_gps,
            detail=detail, languages=languages, mode=mode,
        )

    except HTTPException as http_exc:
        logger.warning("Image upload failed validation (%s)", http_exc.status_code)
        raise http_exc

    except ServiceUnavailableError as e:
        logger.error(f"Vision API unavailable: {str(e)}")
        raise _service_unavailable_exception()

    except Exception as e:
        logger.error(f"Unexpected error during OCR processing: {str(e)}", exc_info=True)
        raise _internal_error_exception()


async def _process_batch_item(
    image: UploadFile,
    *,
    clean: bool, ascii_only: bool,
    include_metadata: bool, include_gps: bool,
    detail: str, languages: Optional[str], mode: str,
) -> Union[OCRResponse, ErrorResponse]:
    """Process one batch image; always returns a result object, never raises."""
    try:
        image_content = await FileValidator.validate_file(image)
        return await _run_ocr(
            image_content, image.filename,
            clean=clean, ascii_only=ascii_only,
            include_metadata=include_metadata, include_gps=include_gps,
            detail=detail, languages=languages, mode=mode,
        )

    except HTTPException as http_exc:
        logger.warning("Batch image failed validation (%s)", http_exc.status_code)
        detail_payload = http_exc.detail if isinstance(http_exc.detail, dict) else {}
        return ErrorResponse(
            success=False,
            error_message=detail_payload.get("error_message", str(http_exc.detail)),
            error_code=detail_payload.get("error_code", "VALIDATION_ERROR"),
            filename=image.filename,
        )

    except ServiceUnavailableError as e:
        logger.error(f"Vision API unavailable: {str(e)}")
        return ErrorResponse(
            success=False,
            error_message="OCR service temporarily unavailable. Please try again in a few moments.",
            error_code="SERVICE_UNAVAILABLE",
            filename=image.filename,
        )

    except Exception as e:
        logger.error("Unexpected batch image processing error (%s)", type(e).__name__)
        return ErrorResponse(
            success=False,
            error_message="Internal server error during OCR processing",
            error_code="INTERNAL_ERROR",
            filename=image.filename,
        )


@router.post(
    "/extract-text/batch",
    response_model=BatchOCRResponse,
    response_model_exclude_none=True,
    responses={
        "400": {"model": ErrorResponse, "description": "Invalid batch request or file"},
        "401": {"model": ErrorResponse, "description": "Missing or invalid API key"},
        "413": {"model": ErrorResponse, "description": "File too large"},
        "429": {"description": "Too many requests - rate limit exceeded"},
        "503": {"model": ErrorResponse, "description": "Service Unavailable"},
        "500": {"model": ErrorResponse, "description": "Internal server error"}
    }
)
@limiter.limit(settings.BATCH_RATE_LIMIT)
async def extract_text_batch(
    request: Request,
    images: List[UploadFile] = File(...),
    clean: bool = Query(False),
    ascii_only: bool = Query(False),
    include_metadata: bool = Query(False),
    include_gps: bool = Query(False),
    detail: Literal["text", "blocks"] = Query("text"),
    languages: Optional[str] = Query(None),
    mode: Literal["document", "sparse"] = Query("document"),
    api_key: str = Depends(require_api_key),
):
    """
    Extract text from multiple uploaded images in a single request.
    Images are processed concurrently. Per-image failures are reported
    in-place in `results`; the request as a whole still returns 200.
    """
    if len(images) > settings.MAX_BATCH_SIZE:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error_message": f"Maximum {settings.MAX_BATCH_SIZE} images per batch request",
                "error_code": "BATCH_SIZE_EXCEEDED"
            }
        )

    results = await asyncio.gather(*[
        _process_batch_item(
            image,
            clean=clean, ascii_only=ascii_only,
            include_metadata=include_metadata, include_gps=include_gps,
            detail=detail, languages=languages, mode=mode,
        )
        for image in images
    ])

    successful = sum(1 for r in results if r.success)
    total_processing_time = sum(
        r.processing_time_ms for r in results if isinstance(r, OCRResponse)
    )

    return BatchOCRResponse(
        success=True,
        results=list(results),
        total_images=len(images),
        successful=successful,
        failed=len(images) - successful,
        total_processing_time_ms=total_processing_time
    )


@router.post(
    "/extract-text/url",
    response_model=OCRResponse,
    response_model_exclude_none=True,
    responses={
        "400": {"model": ErrorResponse, "description": "Invalid or unreachable URL"},
        "401": {"model": ErrorResponse, "description": "Missing or invalid API key"},
        "429": {"description": "Too many requests - rate limit exceeded"},
        "503": {"model": ErrorResponse, "description": "Service Unavailable"},
        "500": {"model": ErrorResponse, "description": "Internal server error"}
    }
)
@limiter.limit(settings.RATE_LIMIT)
async def extract_text_from_url(
    request: Request,
    body: URLOCRRequest,
    clean: bool = Query(False),
    ascii_only: bool = Query(False),
    include_metadata: bool = Query(False),
    include_gps: bool = Query(False),
    detail: Literal["text", "blocks"] = Query("text"),
    languages: Optional[str] = Query(None),
    mode: Literal["document", "sparse"] = Query("document"),
    api_key: str = Depends(require_api_key),
):
    """
    Extract text from an image at a public http(s) URL.

    Private/internal addresses are rejected and redirects are not followed.
    """
    logger.info("Received OCR request for URL")

    try:
        image_content = await fetch_image(body.url)
        return await _run_ocr(
            image_content, None,
            clean=clean, ascii_only=ascii_only,
            include_metadata=include_metadata, include_gps=include_gps,
            detail=detail, languages=languages, mode=mode,
        )

    except InvalidURLError as e:
        logger.warning(f"Rejected URL fetch: {e}")
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                success=False,
                error_message=str(e),
                error_code="INVALID_URL"
            ).model_dump()
        )

    except HTTPException:
        raise

    except ServiceUnavailableError as e:
        logger.error(f"Vision API unavailable: {str(e)}")
        raise _service_unavailable_exception()

    except Exception as e:
        logger.error(f"Unexpected error during URL OCR processing: {str(e)}", exc_info=True)
        raise _internal_error_exception()


@router.post(
    "/extract-text/pdf",
    response_model=PDFOCRResponse,
    response_model_exclude_none=True,
    responses={
        "400": {"model": ErrorResponse, "description": "Invalid PDF"},
        "401": {"model": ErrorResponse, "description": "Missing or invalid API key"},
        "413": {"model": ErrorResponse, "description": "File too large"},
        "429": {"description": "Too many requests - rate limit exceeded"},
        "503": {"model": ErrorResponse, "description": "Service Unavailable"},
        "500": {"model": ErrorResponse, "description": "Internal server error"}
    }
)
@limiter.limit(settings.RATE_LIMIT)
async def extract_text_from_pdf(
    request: Request,
    pdf: UploadFile = File(...),
    clean: bool = Query(False),
    ascii_only: bool = Query(False),
    api_key: str = Depends(require_api_key),
):
    """
    Extract text from an uploaded PDF.

    Uses Vision's synchronous file annotation, which processes the first
    5 pages. Returns per-page text and confidence.
    """
    logger.info("Received PDF OCR request")

    try:
        pdf_content = await FileValidator.validate_pdf(pdf)
        result = await ocr_service.extract_text_from_pdf(pdf_content)

        text = result.text
        if clean and text:
            text = preprocess_text(text, ascii_only=ascii_only)

        message = "Text extracted successfully."
        if not text:
            message = "No text detected in the PDF."
        elif not result.is_complete:
            message = (
                "PDF text may be incomplete. "
                f"Processed {len(result.pages)} page(s). Check the original before using this text."
            )

        return PDFOCRResponse(
            success=True,
            text=text,
            pages=[
                PageResult(page=p.page, text=p.text, confidence=p.confidence)
                for p in result.pages
            ],
            total_pages_processed=len(result.pages),
            total_pages=result.total_pages,
            complete=result.is_complete,
            processing_time_ms=result.processing_time_ms,
            message=message,
        )

    except HTTPException as http_exc:
        logger.warning("PDF upload failed validation (%s)", http_exc.status_code)
        raise http_exc

    except ServiceUnavailableError as e:
        logger.error(f"Vision API unavailable: {str(e)}")
        raise _service_unavailable_exception()

    except Exception as e:
        logger.error(f"Unexpected error during PDF OCR processing: {str(e)}", exc_info=True)
        raise _internal_error_exception()


async def _read_complete_pdf(pdf: UploadFile) -> PDFResult:
    pdf_content = await FileValidator.validate_pdf(pdf)
    result = await ocr_service.extract_text_from_pdf(pdf_content)
    if result.total_pages is None or result.total_pages > settings.MAX_PDF_PAGES or not result.is_complete:
        raise HTTPException(
            status_code=422,
            detail=ErrorResponse(
                success=False,
                error_message=(
                    f"Could not process the complete PDF. Upload a readable PDF "
                    f"with up to {settings.MAX_PDF_PAGES} pages."
                ),
                error_code="PDF_INCOMPLETE",
            ).model_dump(),
        )
    return result


def _validate_analysis_request(
    schema: str, image: Optional[UploadFile], pdf: Optional[UploadFile]
) -> str:
    if not settings.ANALYZE_ENABLED:
        raise HTTPException(
            status_code=503,
            detail=ErrorResponse(
                success=False,
                error_message="Document analysis is disabled. Set ANALYZE_ENABLED=true and configure an LLM provider.",
                error_code="FEATURE_DISABLED"
            ).model_dump()
        )

    schema_name = schema.lower()
    if schema_name not in SCHEMA_REGISTRY:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                success=False,
                error_message=f"Unknown schema '{schema}'. Available: {list(SCHEMA_REGISTRY)}",
                error_code="UNKNOWN_SCHEMA"
            ).model_dump()
        )

    if (image is None) == (pdf is None):
        raise HTTPException(
            status_code=422,
            detail=ErrorResponse(
                success=False,
                error_message="Upload exactly one document using the image or pdf form field.",
                error_code="INVALID_DOCUMENT_UPLOAD",
            ).model_dump(),
        )
    return schema_name


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    response_model_exclude_none=True,
    responses={
        "400": {"model": ErrorResponse, "description": "Invalid file or unknown schema"},
        "401": {"model": ErrorResponse, "description": "Missing or invalid API key"},
        "413": {"model": ErrorResponse, "description": "File too large"},
        "422": {"model": ErrorResponse, "description": "Invalid upload selection or incomplete PDF"},
        "429": {"description": "Too many requests - rate limit exceeded"},
        "502": {"model": ErrorResponse, "description": "LLM returned unusable output"},
        "503": {"model": ErrorResponse, "description": "Analysis disabled or provider unavailable"},
        "500": {"model": ErrorResponse, "description": "Internal server error"}
    }
)
@limiter.limit(settings.ANALYZE_RATE_LIMIT)
async def analyze_document(
    request: Request,
    image: Optional[UploadFile] = File(None, description="Image upload. Provide either image or pdf."),
    pdf: Optional[UploadFile] = File(None, description="PDF upload. Provide either pdf or image."),
    schema: str = Query(..., description=f"Preset schema. One of: {list(SCHEMA_REGISTRY)}"),
    use_blocks: bool = Query(False, description="Image only: use positioned text blocks"),
    languages: Optional[str] = Query(None, description="Image only: OCR language hints, e.g. 'en,bn'"),
    api_key: str = Depends(require_api_key),
):
    """
    Extract structured data from an image or complete PDF, then have the
    configured LLM return JSON validated against the chosen preset schema.

    Disabled by default — set ANALYZE_ENABLED=true and configure an LLM provider.
    """
    schema_name = _validate_analysis_request(schema, image, pdf)
    try:
        blocks = None
        confidence = None
        total_pages = None
        total_pages_processed = None
        if pdf is not None:
            pdf_result = await _read_complete_pdf(pdf)
            total_pages = pdf_result.total_pages
            total_pages_processed = len(pdf_result.pages)
            text = pdf_result.text
            sources = [(page.page, page.text) for page in pdf_result.pages]
        else:
            image_content = await FileValidator.validate_file(image)
            ocr = await ocr_service.extract_text(
                image_content,
                languages=_parse_languages(languages),
                include_blocks=use_blocks,
            )
            text = ocr.text
            blocks = ocr.blocks if use_blocks else None
            confidence = ocr.confidence
            sources = [(None, text)]

        if not text.strip():
            raise HTTPException(
                status_code=400,
                detail=ErrorResponse(
                    success=False,
                    error_message="No text detected in the document; nothing to analyze.",
                    error_code="NO_TEXT_DETECTED"
                ).model_dump()
            )

        result = await analysis_service.analyze(text, schema_name, blocks=blocks)
        missing_fields = missing_invoice_fields(result.data) if schema_name == "invoice" else None
        return AnalyzeResponse(
            success=True,
            schema_name=schema_name,
            data=result.data,
            provider=result.provider,
            model=result.model,
            ocr_confidence=confidence,
            processing_time_ms=result.processing_time_ms,
            cache_hit=result.cache_hit,
            total_pages=total_pages,
            total_pages_processed=total_pages_processed,
            missing_fields=missing_fields,
            field_evidence=find_invoice_evidence(result.data, sources) if missing_fields is not None else None,
            message=("Review needed: fill in missing invoice fields." if missing_fields
                     else "Review the extracted values against the original document."),
        )

    except HTTPException:
        raise

    except ProviderError as e:
        logger.error("LLM provider unavailable (%s)", type(e).__name__)
        raise HTTPException(
            status_code=503,
            detail=ErrorResponse(
                success=False,
                error_message="LLM provider unavailable. Check provider configuration.",
                error_code="PROVIDER_UNAVAILABLE"
            ).model_dump()
        )

    except AnalysisError as e:
        logger.warning("Analysis failed validation")
        raise HTTPException(
            status_code=502,
            detail=ErrorResponse(
                success=False,
                error_message=f"Could not extract structured data: {e}",
                error_code="ANALYSIS_FAILED"
            ).model_dump()
        )

    except ServiceUnavailableError as e:
        logger.error(f"Vision API unavailable: {str(e)}")
        raise _service_unavailable_exception()

    except Exception as e:
        logger.error("Unexpected document analysis error (%s)", type(e).__name__)
        raise _internal_error_exception()


# Mount the extraction routes: /v1 is canonical (shown in /docs); the
# unversioned paths remain as compatible aliases for existing clients.
app.include_router(router, prefix="/v1")
app.include_router(router, include_in_schema=False)
app.mount(
    "/invoice-review",
    StaticFiles(directory=Path(__file__).parent / "web" / "invoice-review", html=True),
    name="invoice-review",
)
