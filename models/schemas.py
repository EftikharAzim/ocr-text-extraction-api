from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Any

class OCRResponse(BaseModel):
    """
    Success response for OCR extraction
    
    Each field explained:
    - success: True/False
    - text: The actual extracted content
    - confidence: How sure the OCR is (0.0 to 1.0)
    - processing_time_ms: How long it took in milliseconds, for monitoring performance
    - message: Any additional info or warnings
    """
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "success": True,
                "text": "Sample extracted text from the image.",
                "confidence": 0.95,
                "processing_time_ms": 1234,
                "message": None
            }
        }
    )
    
    success : bool = Field(..., description="Whether the OCR was successful")
    text : str = Field(..., description="The extracted text from the image")
    confidence : float = Field(..., ge=0.0, le=1.0, description="OCR confidence score between 0 and 1")
    processing_time_ms : int = Field(..., description="Processing time in milliseconds")
    message: Optional[str] = Field(None, description="Additional information or warnings")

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
                        "message": None
                    },
                    {
                        "success": False,
                        "error_message": "File too large",
                        "error_code": "FILE_TOO_LARGE"
                    }
                ],
                "total_images": 2,
                "total_processing_time_ms": 1234
            }
        }
    )

    success: bool = Field(..., description="Whether the batch OCR was successful")
    # Allow mixed OCR result dicts and error dicts
    results: List[Any] = Field(..., description="List of individual OCR results or error objects")
    total_images: int = Field(..., description="Total number of images processed")
    total_processing_time_ms: int = Field(..., description="Total processing time in milliseconds")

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
                "error_code": "FILE_TOO_LARGE"
            }
        }
    )
    
    success : bool = Field(default=False, description="Indicates failure")
    error_message : str = Field(..., description="Error message")
    error_code : str = Field(..., description="Error code")