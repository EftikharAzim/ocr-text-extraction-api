from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Union, Dict, Any


class BoundingBox(BaseModel):
    """Axis-aligned bounding box of a detected text block, in pixel coordinates."""

    x_min: int = Field(..., description="Left edge in pixels")
    y_min: int = Field(..., description="Top edge in pixels")
    x_max: int = Field(..., description="Right edge in pixels")
    y_max: int = Field(..., description="Bottom edge in pixels")


class TextBlock(BaseModel):
    """A single detected text block with position and confidence."""

    text: str = Field(..., description="Text content of the block")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Block-level confidence")
    bounding_box: Optional[BoundingBox] = Field(None, description="Block position in the image")


class OCRResponse(BaseModel):
    """
    Success response for OCR extraction

    Each field explained:
    - success: True/False
    - text: The actual extracted content
    - confidence: How sure the OCR is (0.0 to 1.0)
    - processing_time_ms: How long it took in milliseconds, for monitoring performance
    - message: Any additional info or warnings
    - filename: Original upload filename (set in batch responses)
    - detected_language: BCP-47 code of the dominant detected language, if available
    - blocks: Per-block text/position/confidence (only when detail=blocks)
    - metadata: Image metadata (only when include_metadata=true)
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "success": True,
                "text": "Sample extracted text from the image.",
                "confidence": 0.95,
                "processing_time_ms": 1234,
                "message": "Text extracted successfully.",
                "filename": "invoice.jpg",
                "detected_language": "en",
                "blocks": None,
                "metadata": None,
            }
        }
    )

    success: bool = Field(..., description="Whether the OCR was successful")
    text: str = Field(..., description="The extracted text from the image")
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="OCR confidence score between 0 and 1"
    )
    processing_time_ms: int = Field(..., description="Processing time in milliseconds")
    message: Optional[str] = Field(None, description="Additional information or warnings")
    filename: Optional[str] = Field(None, description="Original filename of the uploaded image")
    detected_language: Optional[str] = Field(
        None, description="Dominant detected language code (e.g. 'en', 'bn')"
    )
    blocks: Optional[List[TextBlock]] = Field(
        None, description="Detected text blocks (when detail=blocks)"
    )
    metadata: Optional[Dict[str, Any]] = Field(
        None, description="Image metadata (when include_metadata=true)"
    )


class ErrorResponse(BaseModel):
    """
    Error response

    When to use:
    - File validation fails
    - OCR processing fails
    - Any handled exception
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "success": False,
                "error_message": "File size exceeds 10MB limit.",
                "error_code": "FILE_TOO_LARGE",
            }
        }
    )

    success: bool = Field(default=False, description="Indicates failure")
    error_message: str = Field(..., description="Error message")
    error_code: str = Field(..., description="Error code")
    filename: Optional[str] = Field(
        None, description="Filename the error relates to (batch responses)"
    )


class BatchOCRResponse(BaseModel):
    """
    Response for batch OCR extraction
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "success": True,
                "results": [
                    {
                        "success": True,
                        "text": "Sample extracted text from image 1.",
                        "confidence": 0.95,
                        "processing_time_ms": 1234,
                        "message": "Text extracted successfully.",
                        "filename": "image1.jpg",
                    },
                    {
                        "success": False,
                        "error_message": "File too large",
                        "error_code": "FILE_TOO_LARGE",
                        "filename": "image2.jpg",
                    },
                ],
                "total_images": 2,
                "successful": 1,
                "failed": 1,
                "total_processing_time_ms": 1234,
            }
        }
    )

    success: bool = Field(..., description="Whether the batch request as a whole was accepted")
    results: List[Union[OCRResponse, ErrorResponse]] = Field(
        ..., description="Per-image OCR results or error objects, in upload order"
    )
    total_images: int = Field(..., description="Total number of images processed")
    successful: int = Field(..., description="Number of images processed successfully")
    failed: int = Field(..., description="Number of images that failed")
    total_processing_time_ms: int = Field(..., description="Total processing time in milliseconds")


class PageResult(BaseModel):
    """OCR result for a single PDF page."""

    page: int = Field(..., description="1-based page number")
    text: str = Field(..., description="Extracted text for the page")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Page-level confidence")


class PDFOCRResponse(BaseModel):
    """Response for PDF text extraction."""

    success: bool = Field(..., description="Whether the extraction succeeded")
    text: str = Field(..., description="Full extracted text across all processed pages")
    pages: List[PageResult] = Field(..., description="Per-page results")
    total_pages_processed: int = Field(..., description="Number of pages processed")
    total_pages: Optional[int] = Field(None, description="Total pages reported by OCR")
    complete: bool = Field(..., description="Whether every page was processed")
    processing_time_ms: int = Field(..., description="Processing time in milliseconds")
    message: Optional[str] = Field(None, description="Additional information or warnings")


class URLOCRRequest(BaseModel):
    """Request body for extracting text from an image at a URL."""

    model_config = ConfigDict(
        json_schema_extra={"example": {"url": "https://example.com/sample.jpg"}}
    )
    url: str = Field(..., description="Publicly reachable http(s) URL of a JPG/PNG/GIF image")
