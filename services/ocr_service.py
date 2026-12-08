import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from typing import List, Optional

from google.api_core import exceptions as gcloud_exceptions
from google.cloud import vision

from config.settings import settings
from exceptions.custom_exceptions import ServiceUnavailableError
from logger import logger
from utils import metrics
from utils.cache import build_cache

# Vision API errors that mean "try again later", not "your request is bad"
_TRANSIENT_GCLOUD_ERRORS = (
    gcloud_exceptions.ResourceExhausted,
    gcloud_exceptions.ServiceUnavailable,
    gcloud_exceptions.DeadlineExceeded,
    gcloud_exceptions.GatewayTimeout,
    gcloud_exceptions.InternalServerError,
)


@dataclass
class OCRResult:
    """Result of a single OCR extraction."""
    text: str
    confidence: float
    processing_time_ms: int
    detected_language: Optional[str] = None
    blocks: Optional[List[dict]] = None
    cache_hit: bool = False


@dataclass
class PDFPageResult:
    page: int
    text: str
    confidence: float


@dataclass
class PDFResult:
    """Result of a PDF extraction."""
    text: str
    pages: List[PDFPageResult] = field(default_factory=list)
    processing_time_ms: int = 0
    total_pages: Optional[int] = None

    @property
    def is_complete(self) -> bool:
        return (
            self.total_pages is not None
            and self.total_pages > 0
            and len(self.pages) == self.total_pages
            and sorted(page.page for page in self.pages) == list(range(1, self.total_pages + 1))
        )


class OCRService:
    """
    Handles Google Cloud Vision API integration.

    All public methods are async: the blocking Vision client calls run in a
    worker thread (asyncio.to_thread) so they never block the event loop.
    """

    def __init__(self):
        """Initialize Vision API client"""
        try:
            self.client = vision.ImageAnnotatorClient()
            # In-memory LRU by default; Redis-backed when REDIS_URL is set
            # (shared across instances).
            self.cache = build_cache()
            # Backpressure: bound concurrent Vision calls so a traffic burst
            # queues here instead of stampeding the API quota.
            self._vision_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_VISION_CALLS)
            logger.info("Vision API client initialized successfully")

        except Exception as e:
            logger.error(f"Failed to initialize Vision API client: {e}")
            raise

    async def extract_text(
        self,
        image_content: bytes,
        languages: Optional[List[str]] = None,
        mode: str = "document",
        include_blocks: bool = False,
    ) -> OCRResult:
        """
        Extract text from image using Vision API.

        Args:
            image_content: Raw image bytes (already validated)
            languages: Optional language hints (e.g. ["en", "bn"])
            mode: "document" (dense text, default) or "sparse" (signs/photos)
            include_blocks: Include per-block text, confidence and bounding boxes

        Returns:
            OCRResult
        """
        cache_key = ":".join([
            hashlib.sha256(image_content).hexdigest(),
            mode,
            ",".join(languages or ()),
            str(include_blocks),
        ])
        cached = await self.cache.get(cache_key)
        if cached is not None:
            logger.debug("Cache hit for OCR extraction")
            metrics.record_cache_hit()
            return OCRResult(cache_hit=True, **cached)
        metrics.record_cache_miss()

        async with self._vision_semaphore:
            result = await asyncio.to_thread(
                self._extract_sync, image_content, languages, mode, include_blocks
            )
        await self.cache.put(cache_key, {
            "text": result.text,
            "confidence": result.confidence,
            "processing_time_ms": result.processing_time_ms,
            "detected_language": result.detected_language,
            "blocks": result.blocks,
        })
        return result

    async def extract_text_from_pdf(self, pdf_content: bytes) -> PDFResult:
        """
        Extract text from a PDF using Vision's synchronous file annotation.
        Processes the first MAX_PDF_PAGES pages (Vision sync limit is 5).
        """
        async with self._vision_semaphore:
            return await asyncio.to_thread(self._extract_pdf_sync, pdf_content)

    # ------------------------------------------------------------------
    # Internal sync workers (run in a thread via asyncio.to_thread)
    # ------------------------------------------------------------------

    def _extract_sync(
        self,
        image_content: bytes,
        languages: Optional[List[str]],
        mode: str,
        include_blocks: bool,
    ) -> OCRResult:
        start_time = time.time()
        logger.debug(f"Starting OCR extraction for image of size: {len(image_content)} bytes")

        try:
            image = vision.Image(content=image_content)
            kwargs = {"timeout": settings.VISION_TIMEOUT_SECONDS}
            if languages:
                kwargs["image_context"] = {"language_hints": languages}

            logger.debug(f"Sending request to Google Vision API (mode={mode})")
            if mode == "sparse":
                response = self.client.text_detection(image=image, **kwargs)
            else:
                response = self.client.document_text_detection(image=image, **kwargs)

            processing_time_ms = int((time.time() - start_time) * 1000)
            logger.debug(f"Received response from Vision API in {processing_time_ms}ms")

            self._raise_on_response_error(response)

            texts = response.full_text_annotation
            if not texts:
                logger.warning("No text detected in image")
                return OCRResult(text="", confidence=0.0, processing_time_ms=processing_time_ms)

            extracted_text = texts.text or ""
            confidence = self._calculate_confidence(response)
            logger.debug(f"Extracted {len(extracted_text)} characters with confidence {confidence:.2f}")

            return OCRResult(
                text=extracted_text,
                confidence=confidence,
                processing_time_ms=processing_time_ms,
                detected_language=self._detect_language(response),
                blocks=self._extract_blocks(response) if include_blocks else None,
            )

        except ServiceUnavailableError:
            logger.error("Vision API service is unavailable")
            raise

        except _TRANSIENT_GCLOUD_ERRORS as e:
            logger.error(f"Transient Vision API error: {e}")
            raise ServiceUnavailableError(f"Vision API unavailable: {e}")

        except Exception as e:
            processing_time_ms = int((time.time() - start_time) * 1000)
            logger.error(f"OCR processing failed after {processing_time_ms}ms: {str(e)}")
            raise Exception(f"OCR processing failed: {str(e)}")

    def _extract_pdf_sync(self, pdf_content: bytes) -> PDFResult:
        start_time = time.time()
        logger.debug(f"Starting PDF OCR for file of size: {len(pdf_content)} bytes")

        try:
            request = vision.AnnotateFileRequest(
                input_config=vision.InputConfig(
                    content=pdf_content, mime_type="application/pdf"
                ),
                features=[
                    vision.Feature(type_=vision.Feature.Type.DOCUMENT_TEXT_DETECTION)
                ],
                # No `pages`: the sync API processes the first 5 pages by default
            )
            response = self.client.batch_annotate_files(
                requests=[request], timeout=settings.VISION_TIMEOUT_SECONDS
            )
            processing_time_ms = int((time.time() - start_time) * 1000)

            file_response = response.responses[0]
            if getattr(getattr(file_response, "error", None), "message", None):
                raise Exception(f"Vision API error: {file_response.error.message}")

            pages: List[PDFPageResult] = []
            full_text_parts: List[str] = []
            for idx, page_response in enumerate(file_response.responses, start=1):
                self._raise_on_response_error(page_response)
                annotation = page_response.full_text_annotation
                page_text = annotation.text if annotation else ""
                page_confidence = (
                    self._calculate_confidence(page_response) if annotation else 0.0
                )
                page_number = getattr(page_response.context, "page_number", 0) or idx
                pages.append(
                    PDFPageResult(page=page_number, text=page_text, confidence=page_confidence)
                )
                if page_text:
                    full_text_parts.append(page_text)

            return PDFResult(
                text="\n".join(full_text_parts),
                pages=pages,
                processing_time_ms=processing_time_ms,
                total_pages=file_response.total_pages or None,
            )

        except ServiceUnavailableError:
            raise

        except _TRANSIENT_GCLOUD_ERRORS as e:
            logger.error(f"Transient Vision API error during PDF OCR: {e}")
            raise ServiceUnavailableError(f"Vision API unavailable: {e}")

        except Exception as e:
            processing_time_ms = int((time.time() - start_time) * 1000)
            logger.error(f"PDF OCR failed after {processing_time_ms}ms: {str(e)}")
            raise Exception(f"PDF OCR processing failed: {str(e)}")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _raise_on_response_error(response) -> None:
        """Classify errors embedded in a Vision response."""
        if hasattr(response, "error") and getattr(response.error, "message", None):
            error_msg = response.error.message.lower()
            logger.error(f"Vision API error: {response.error.message}")
            if any(keyword in error_msg for keyword in ["quota", "limit", "unavailable"]):
                raise ServiceUnavailableError(
                    f"Vision API unavailable: {response.error.message}"
                )
            raise Exception(f"Vision API error: {response.error.message}")

    @staticmethod
    def _detect_language(response) -> Optional[str]:
        """Pick the dominant detected language code from the response, if any."""
        try:
            pages = response.full_text_annotation.pages
            best_code, best_conf = None, -1.0
            for page in pages:
                for lang in page.property.detected_languages:
                    code = getattr(lang, "language_code", None)
                    conf = getattr(lang, "confidence", 0.0) or 0.0
                    if isinstance(code, str) and code and conf >= best_conf:
                        best_code, best_conf = code, conf
            return best_code
        except Exception:
            return None

    @staticmethod
    def _extract_blocks(response) -> Optional[List[dict]]:
        """Build per-block text + confidence + bounding box from the response."""
        try:
            blocks = []
            for page in response.full_text_annotation.pages:
                for block in page.blocks:
                    words = []
                    for paragraph in block.paragraphs:
                        for word in paragraph.words:
                            words.append("".join(s.text for s in word.symbols))
                    bounding_box = None
                    vertices = getattr(block.bounding_box, "vertices", None)
                    if vertices:
                        xs = [v.x for v in vertices]
                        ys = [v.y for v in vertices]
                        bounding_box = {
                            "x_min": min(xs), "y_min": min(ys),
                            "x_max": max(xs), "y_max": max(ys),
                        }
                    blocks.append({
                        "text": " ".join(words),
                        "confidence": round(getattr(block, "confidence", 0.0) or 0.0, 2),
                        "bounding_box": bounding_box,
                    })
            return blocks
        except Exception as e:
            logger.warning(f"Block extraction failed: {e}")
            return None

    def _calculate_confidence(self, response) -> float:
        """
        Calculate confidence from Vision API response
        """
        logger.debug("Calculating confidence from Vision API response")
        try:
            pages = response.full_text_annotation.pages

            if not pages:
                return 0.0

            # Calculate average confidence across all pages
            total_confidence = 0.0
            page_count = 0

            for page in pages:
                if hasattr(page, 'confidence') and page.confidence > 0:
                    total_confidence += page.confidence
                    page_count += 1

            if page_count > 0:
                avg_confidence = total_confidence / page_count
                return round(avg_confidence, 2)

            # Fallback: If no page confidence, check blocks
            # (Some responses don't have page confidence but have block confidence)
            block_confidences = []
            for page in pages:
                for block in page.blocks:
                    if hasattr(block, 'confidence') and block.confidence > 0:
                        block_confidences.append(block.confidence)

            if block_confidences:
                avg_confidence = sum(block_confidences) / len(block_confidences)
                return round(avg_confidence, 2)

            # If still no confidence data, text was detected but no confidence available
            # use default threshold
            return settings.DEFAULT_OCR_CONFIDENCE_THRESHOLD

        except Exception as e:
            # If confidence calculation fails, don't fail the whole request
            logger.warning(f"Confidence calculation failed: {e}. Defaulting to {settings.DEFAULT_OCR_CONFIDENCE_THRESHOLD}")
            return settings.DEFAULT_OCR_CONFIDENCE_THRESHOLD
