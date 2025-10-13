from typing import List
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from exceptions.custom_exceptions import ServiceUnavailableError
from models.schemas import BatchOCRResponse, OCRResponse, ErrorResponse
from services.ocr_service import OCRService
from utils.validators import FileValidator
from config.settings import settings
from logger import logger
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

app = FastAPI(
    title=settings.APP_TITLE,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION
)

ocr_service = OCRService()

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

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

@app.post(
    "/extract-text",
    response_model=OCRResponse,
    responses={
        "400": {"model": ErrorResponse, "description": "Invalid file"},
        "413": {"model": ErrorResponse, "description": "File too large"},
        "429": {"description": "Too many requests - rate limit exceeded"},
        "503": {"model": ErrorResponse, "description": "Service Unavailable"},
        "500": {"model": ErrorResponse, "description": "Internal server error"}
    }
)
@limiter.limit("10/minute")
async def extract_text(request: Request, image: UploadFile = File(...)):
    """
    Extract text from an uploaded image
    
    Rate limit: 10 requests per minute per IP address

    Args:
        request: FastAPI request object (for rate limiting)
        image: JPG/JPEG image file (max 10MB)
    
    Returns:
        OCRResponse with extracted text and confidence
    """
    logger.info(f"Received OCR request for file: {image.filename}")
    
    try:
        # Step 1: Validate the uploaded image
        logger.debug("Validating uploaded image")
        image_content = await FileValidator.validate_file(image)
        logger.debug(f"Image validation successful. Size: {len(image_content)} bytes")
        
        # Step 2: Extract text using OCR service
        text, confidence, processing_time = ocr_service.extract_text(image_content)
        message = None
        if not text:
            message = "No text detected in the image. The image may not contain readable text."
        elif confidence < 0.5:
            message = "Low confidence detection. Text extraction may be inaccurate due to image quality."
        
        logger.info(f"Text extraction successful. Length: {len(text)} chars, "
                   f"Confidence: {confidence:.2f}, Time: {processing_time}ms")
        message = "Text extracted successfully."
        
        # Step 3: Return structured response
        return OCRResponse(
            success=True,
            text=text,
            confidence=confidence,
            processing_time_ms=processing_time,
            message=message
        )
    
    except HTTPException as http_exc:
        logger.warning(f"Validation error for {image.filename}: {http_exc.detail}")
        raise http_exc
    
    except ServiceUnavailableError as e:
        logger.error(f"Vision API unavailable: {str(e)}")
        raise HTTPException(
            status_code=503,
            detail=ErrorResponse(
                success=False,
                error_message="OCR service temporarily unavailable. Please try again in a few moments.",
                error_code="SERVICE_UNAVAILABLE"
            ).model_dump()
        )
    
    except Exception as e:
        logger.error(f"Unexpected error during OCR processing: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=ErrorResponse(
                success=False,
                error_message="Internal server error during OCR processing",
                error_code="INTERNAL_ERROR"
            ).model_dump()
        )
    
@app.post(
    "/extract-text/batch",
    response_model=BatchOCRResponse,
    responses={
        "400": {"model": ErrorResponse, "description": "Invalid batch request or file"},
        "413": {"model": ErrorResponse, "description": "File too large"},
        "503": {"model": ErrorResponse, "description": "Service Unavailable"},
        "500": {"model": ErrorResponse, "description": "Internal server error"}
    }
)
async def extract_text_batch(images: List[UploadFile] = File(...)):
    """
    Extract text from multiple uploaded images in a single request.
    
    Args:
        images: List of JPG/JPEG image files (each max 10MB)
    """

    if len(images) > 5:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error_message": "Maximum 5 images per batch request",
                "error_code": "BATCH_SIZE_EXCEEDED"
            }
        )
    
    results = []
    total_processing_time = 0

    for image in images:
        try:
            # Validate each image
            image_content = await FileValidator.validate_file(image)
            text, confidence, processing_time = ocr_service.extract_text(image_content)
            total_processing_time += processing_time

            message = None
            if not text:
                message = "No text detected in the image. The image may not contain readable text."
            elif confidence < 0.5:
                message = "Low confidence detection. Text extraction may be inaccurate due to image quality."
            
            results.append(OCRResponse(
                success=True,
                text=text,
                confidence=confidence,
                processing_time_ms=processing_time,
                message=message or "Text extracted successfully."
            ).model_dump())
        
        except HTTPException as http_exc:
            logger.warning(f"Validation error for {image.filename}: {http_exc.detail}")
            # http_exc.detail may be a dict or a string
            detail = http_exc.detail if isinstance(http_exc.detail, dict) else {}
            results.append(ErrorResponse(
                success=False,
                error_message=detail.get("error_message", str(http_exc.detail)),
                error_code=detail.get("error_code", "VALIDATION_ERROR")
            ).model_dump())
        
        except ServiceUnavailableError as e:
            logger.error(f"Vision API unavailable: {str(e)}")
            results.append(ErrorResponse(
                success=False,
                error_message="OCR service temporarily unavailable. Please try again in a few moments.",
                error_code="SERVICE_UNAVAILABLE"
            ).model_dump())
        
        except Exception as e:
            logger.error(f"Unexpected error during OCR processing for {image.filename}: {str(e)}", exc_info=True)
            results.append(ErrorResponse(
                success=False,
                error_message="Internal server error during OCR processing",
                error_code="INTERNAL_ERROR"
            ).model_dump())

    return BatchOCRResponse(
        success=True,
        results=results,
        total_images=len(images),
        total_processing_time_ms=total_processing_time
    )