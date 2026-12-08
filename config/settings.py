from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator
from typing import List


class Settings(BaseSettings):
    """
    Centralized configuration for the OCR API application.
    """

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)

    # API settings
    APP_TITLE: str = "OCR Text Extraction API"
    APP_DESCRIPTION: str = "API for extracting text from images using Google Cloud Vision"
    APP_VERSION: str = "1.3.0"
    DEBUG: bool = False

    # File validation settings
    MAX_FILE_SIZE_MB: int = 10
    ALLOWED_IMAGE_FORMATS: List[str] = ["JPEG", "JPG", "PNG", "GIF"]
    ALLOWED_CONTENT_TYPES: List[str] = ["image/jpg", "image/jpeg", "image/png", "image/gif"]
    ALLOWED_EXTENSIONS: List[str] = [".jpg", ".jpeg", ".png", ".gif"]

    # PDF settings (Vision sync file annotation supports up to 5 pages)
    MAX_PDF_SIZE_MB: int = 10
    MAX_PDF_PAGES: int = 5

    # Rate limiting
    RATE_LIMIT: str = "10/minute"
    BATCH_RATE_LIMIT: str = "5/minute"

    # Batch settings
    MAX_BATCH_SIZE: int = 5

    # OCR settings
    DEFAULT_OCR_CONFIDENCE_THRESHOLD: float = 0.75
    LOW_CONFIDENCE_THRESHOLD: float = 0.5
    VISION_TIMEOUT_SECONDS: float = 30.0
    CACHE_MAX_ENTRIES: int = 128
    CACHE_TTL_SECONDS: int = 3600  # Redis cache entry TTL

    # Backpressure: max concurrent in-flight Vision API calls per instance.
    # Beyond this, requests queue instead of stampeding the quota.
    MAX_CONCURRENT_VISION_CALLS: int = 8

    # Distributed state. When set (redis://host:6379), rate limiting and the
    # OCR cache become Redis-backed and therefore correct across instances.
    # When empty, both fall back to per-instance memory.
    REDIS_URL: str = ""

    # Reject requests whose Content-Length exceeds this before parsing the
    # body. Cloud Run's own HTTP/1 limit is 32MB; match it.
    MAX_REQUEST_BODY_MB: int = 32

    # CORS: comma-separated allowed origins. Empty disables CORS headers.
    ALLOWED_ORIGINS: str = ""

    # URL fetching (for /extract-text/url)
    URL_FETCH_TIMEOUT_SECONDS: float = 10.0

    # Authentication: comma-separated API keys. Empty string disables auth.
    API_KEYS: str = ""
    PRIVATE_PILOT: bool = False

    @model_validator(mode="after")
    def require_pilot_key(self):
        if self.PRIVATE_PILOT and not self.api_key_set:
            raise ValueError("PRIVATE_PILOT requires at least one API key")
        return self

    # ---- Document analysis (LLM structured extraction) ----
    # Off by default: the OCR API runs fine without any LLM provider configured.
    ANALYZE_ENABLED: bool = False
    ANALYZE_RATE_LIMIT: str = "10/minute"
    ANALYZE_MAX_TOKENS: int = 4096
    LLM_TIMEOUT_SECONDS: float = 60.0
    # Provider is pluggable:
    #   "openai_compatible" — OpenAI, Groq, OpenRouter, Together, Ollama, vLLM,
    #                         LM Studio (anything OpenAI-chat-API-shaped).
    #   "anthropic"         — native Anthropic SDK.
    # Default points at a local Ollama instance, which is free and needs no key.
    LLM_PROVIDER: str = "openai_compatible"

    # OpenAI-compatible provider (default = local Ollama, free, no key)
    LLM_BASE_URL: str = "http://localhost:11434/v1"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "llama3.1"

    # Anthropic provider (only used when LLM_PROVIDER=anthropic)
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-opus-4-8"

    LOG_LEVEL: str = "INFO"
    # "text" for human-readable logs, "json" for structured logs that
    # Cloud Logging parses (severity, message, request_id as fields).
    LOG_FORMAT: str = "text"
    # File logging is off by default: on Cloud Run the filesystem is in-memory,
    # so log files silently consume the instance's RAM. Stdout goes to Cloud Logging.
    LOG_TO_FILE: bool = False
    LOG_FILE: str = "logs/ocr_api.log"

    @property
    def api_key_set(self) -> frozenset:
        return frozenset(k.strip() for k in self.API_KEYS.split(",") if k.strip())

    @property
    def allowed_origins_list(self) -> list:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]


settings = Settings()
