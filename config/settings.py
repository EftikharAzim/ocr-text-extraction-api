from pydantic_settings import BaseSettings
from pydantic import ConfigDict
from typing import List

class Settings(BaseSettings):
    """
    Centralized configuration for the OCR API application.
    """
    model_config = ConfigDict(
        env_file=".env",
        case_sensitive=True
    )
    
    # API settings
    APP_TITLE: str = "OCR Text Extraction API"
    APP_DESCRIPTION: str = "API for extracting text from images using Google Cloud Vision"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # File validation settings
    MAX_FILE_SIZE_MB: int = 10
    ALLOWED_IMAGE_FORMATS: List[str] = [
        "JPEG",
        "JPG",
        "PNG",
        "GIF"
    ]
    ALLOWED_CONTENT_TYPES: List[str] = [
        "image/jpg",
        "image/jpeg",
        "image/png",
        "image/gif"
    ]
    ALLOWED_EXTENSIONS: List[str] = [
        ".jpg",
        ".jpeg",
        ".png",
        ".gif"
    ]

    # OCR settings
    DEFAULT_OCR_CONFIDENCE_THRESHOLD: float = 0.75

    LOG_LEVEL: str = "DEBUG"
    LOG_FILE: str = "logs/ocr_api.log"

settings = Settings()