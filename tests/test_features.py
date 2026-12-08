"""
Tests for v1.1 features: honest result messages, text cleanup, metadata,
blocks/language passthrough, URL extraction (SSRF guard), PDF extraction,
API-key auth, and the /metrics endpoint.
"""
import importlib
import sys

import pytest

import services.ocr_service as ocr_service_module
from config.settings import settings
from exceptions.custom_exceptions import InvalidURLError
from services.ocr_service import OCRResult, PDFPageResult, PDFResult


class FeatureDummyOCR:
    """Mock OCRService with configurable image and PDF results."""

    def __init__(self, result: OCRResult = None, pdf_result: PDFResult = None):
        self.result = result or OCRResult(text="Hello", confidence=0.9, processing_time_ms=10)
        self.pdf_result = pdf_result
        self.last_kwargs = None

    async def extract_text(self, image_content: bytes, languages=None,
                           mode="document", include_blocks=False):
        self.last_kwargs = {
            "languages": languages, "mode": mode, "include_blocks": include_blocks
        }
        return self.result

    async def extract_text_from_pdf(self, pdf_content: bytes):
        return self.pdf_result


def make_client(mock_ocr):
    """Patch OCRService, reimport main, and return a TestClient."""
    ocr_service_module.OCRService = lambda: mock_ocr
    if 'main' in sys.modules:
        del sys.modules['main']
    main = importlib.import_module('main')

    from fastapi.testclient import TestClient
    return TestClient(main.app)


def jpeg_upload(image_bytes_factory, **params):
    img = image_bytes_factory('JPEG', size=(50, 50))
    return {"image": ("test.jpg", img, "image/jpeg")}


@pytest.mark.unit
class TestResultMessages:
    """The message must reflect the actual result (regression test for the
    bug where every response said 'Text extracted successfully.')."""

    def test_no_text_message(self, image_bytes_factory):
        mock = FeatureDummyOCR(OCRResult(text="", confidence=0.0, processing_time_ms=5))
        client = make_client(mock)
        response = client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        assert response.status_code == 200
        data = response.json()
        assert data["text"] == ""
        assert data["message"].startswith("No text detected")

    def test_low_confidence_message(self, image_bytes_factory):
        mock = FeatureDummyOCR(OCRResult(text="blurry", confidence=0.3, processing_time_ms=5))
        client = make_client(mock)
        response = client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        data = response.json()
        assert data["message"].startswith("Low confidence")

    def test_success_message(self, image_bytes_factory):
        mock = FeatureDummyOCR(OCRResult(text="clear text", confidence=0.95, processing_time_ms=5))
        client = make_client(mock)
        response = client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        data = response.json()
        assert data["message"] == "Text extracted successfully."


@pytest.mark.unit
class TestQueryParams:

    def test_clean_param_normalizes_text(self, image_bytes_factory):
        mock = FeatureDummyOCR(OCRResult(
            text="exam-\nple   text\n\nhere", confidence=0.9, processing_time_ms=5
        ))
        client = make_client(mock)
        response = client.post("/extract-text?clean=true", files=jpeg_upload(image_bytes_factory))
        data = response.json()
        assert data["text"] == "example text here"

    def test_without_clean_text_is_raw(self, image_bytes_factory):
        mock = FeatureDummyOCR(OCRResult(
            text="exam-\nple", confidence=0.9, processing_time_ms=5
        ))
        client = make_client(mock)
        response = client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        assert response.json()["text"] == "exam-\nple"

    def test_include_metadata(self, image_bytes_factory):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post(
            "/extract-text?include_metadata=true", files=jpeg_upload(image_bytes_factory)
        )
        data = response.json()
        assert data["metadata"]["format"] == "JPEG"
        assert data["metadata"]["width"] == 50
        assert data["metadata"]["height"] == 50
        # GPS must be stripped unless explicitly requested
        assert "gps" not in data["metadata"]

    def test_metadata_absent_by_default(self, image_bytes_factory):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        assert "metadata" not in response.json()

    def test_blocks_and_language_passthrough(self, image_bytes_factory):
        mock = FeatureDummyOCR(OCRResult(
            text="Hello", confidence=0.9, processing_time_ms=5,
            detected_language="en",
            blocks=[{
                "text": "Hello",
                "confidence": 0.91,
                "bounding_box": {"x_min": 1, "y_min": 2, "x_max": 30, "y_max": 12},
            }],
        ))
        client = make_client(mock)
        response = client.post(
            "/extract-text?detail=blocks", files=jpeg_upload(image_bytes_factory)
        )
        data = response.json()
        assert data["detected_language"] == "en"
        assert data["blocks"][0]["text"] == "Hello"
        assert data["blocks"][0]["bounding_box"]["x_max"] == 30
        # The endpoint asked the service for blocks
        assert mock.last_kwargs["include_blocks"] is True

    def test_languages_and_mode_forwarded(self, image_bytes_factory):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        client.post(
            "/extract-text?languages=en,bn&mode=sparse",
            files=jpeg_upload(image_bytes_factory),
        )
        assert mock.last_kwargs["languages"] == ["en", "bn"]
        assert mock.last_kwargs["mode"] == "sparse"

    def test_invalid_mode_rejected(self, image_bytes_factory):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post(
            "/extract-text?mode=bogus", files=jpeg_upload(image_bytes_factory)
        )
        assert response.status_code == 422


@pytest.mark.unit
class TestURLValidation:
    """SSRF guard: private/internal addresses must be rejected."""

    @pytest.mark.parametrize("bad_url", [
        "ftp://example.com/image.jpg",          # bad scheme
        "http://localhost/image.jpg",           # loopback
        "http://127.0.0.1/image.jpg",           # loopback IP
        "http://169.254.169.254/latest/meta",   # cloud metadata (link-local)
        "http://10.0.0.5/image.jpg",            # private range
        "http://192.168.1.1/image.jpg",         # private range
    ])
    def test_validate_url_rejects(self, bad_url):
        from utils.url_fetcher import validate_url
        with pytest.raises(InvalidURLError):
            validate_url(bad_url)

    def test_url_endpoint_rejects_private_url(self):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post(
            "/extract-text/url", json={"url": "http://127.0.0.1/image.jpg"}
        )
        assert response.status_code == 400
        assert response.json()["detail"]["error_code"] == "INVALID_URL"


@pytest.mark.unit
class TestPDFEndpoint:

    def test_pdf_success(self):
        pdf_result = PDFResult(
            text="Page one text\nPage two text",
            pages=[
                PDFPageResult(page=1, text="Page one text", confidence=0.93),
                PDFPageResult(page=2, text="Page two text", confidence=0.88),
            ],
            processing_time_ms=400,
            total_pages=2,
        )
        mock = FeatureDummyOCR(pdf_result=pdf_result)
        client = make_client(mock)

        files = {"pdf": ("doc.pdf", b"%PDF-1.4 fake pdf bytes", "application/pdf")}
        response = client.post("/extract-text/pdf", files=files)

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["total_pages_processed"] == 2
        assert data["total_pages"] == 2
        assert data["complete"] is True
        assert data["pages"][0]["page"] == 1
        assert data["pages"][1]["text"] == "Page two text"
        assert "Page one text" in data["text"]

    def test_pdf_reports_partial_text(self):
        result = PDFResult(
            text="Page one", pages=[PDFPageResult(page=1, text="Page one", confidence=0.9)],
            total_pages=6,
        )
        client = make_client(FeatureDummyOCR(pdf_result=result))
        files = {"pdf": ("doc.pdf", b"%PDF-1.4 fake pdf bytes", "application/pdf")}

        response = client.post("/v1/extract-text/pdf", files=files)

        assert response.status_code == 200
        assert response.json()["complete"] is False
        assert response.json()["total_pages"] == 6
        assert response.json()["total_pages_processed"] == 1

    def test_pdf_rejects_non_pdf_bytes(self):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        files = {"pdf": ("doc.pdf", b"not a pdf at all", "application/pdf")}
        response = client.post("/extract-text/pdf", files=files)
        assert response.status_code == 400
        assert response.json()["detail"]["error_code"] == "INVALID_PDF"

    def test_pdf_rejects_wrong_content_type(self):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        files = {"pdf": ("doc.pdf", b"%PDF-1.4", "text/plain")}
        response = client.post("/extract-text/pdf", files=files)
        assert response.status_code == 400
        assert response.json()["detail"]["error_code"] == "INVALID_CONTENT_TYPE"


@pytest.mark.unit
class TestAPIKeyAuth:

    def test_auth_disabled_by_default(self, image_bytes_factory):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        assert response.status_code == 200

    def test_missing_key_rejected_when_configured(self, image_bytes_factory, monkeypatch):
        monkeypatch.setattr(settings, "API_KEYS", "secret-key-1,secret-key-2")
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        assert response.status_code == 401
        assert response.json()["detail"]["error_code"] == "MISSING_API_KEY"

    def test_invalid_key_rejected(self, image_bytes_factory, monkeypatch):
        monkeypatch.setattr(settings, "API_KEYS", "secret-key-1")
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post(
            "/extract-text",
            files=jpeg_upload(image_bytes_factory),
            headers={"X-API-Key": "wrong-key"},
        )
        assert response.status_code == 401
        assert response.json()["detail"]["error_code"] == "INVALID_API_KEY"

    def test_valid_key_accepted(self, image_bytes_factory, monkeypatch):
        monkeypatch.setattr(settings, "API_KEYS", "secret-key-1")
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.post(
            "/extract-text",
            files=jpeg_upload(image_bytes_factory),
            headers={"X-API-Key": "secret-key-1"},
        )
        assert response.status_code == 200


@pytest.mark.unit
class TestObservability:

    def test_metrics_endpoint(self, image_bytes_factory):
        mock = FeatureDummyOCR()
        client = make_client(mock)

        client.post("/extract-text", files=jpeg_upload(image_bytes_factory))
        response = client.get("/metrics")

        assert response.status_code == 200
        data = response.json()
        assert data["requests_total"] >= 1
        assert "/extract-text" in data["requests_by_endpoint"]
        assert "cache" in data
        assert "average_latency_ms" in data

    def test_request_id_header(self):
        mock = FeatureDummyOCR()
        client = make_client(mock)
        response = client.get("/")
        assert "X-Request-ID" in response.headers
        assert len(response.headers["X-Request-ID"]) == 12


@pytest.mark.unit
class TestProductionHardening:

    def test_v1_alias_works(self, image_bytes_factory):
        """Extraction endpoints are mounted at /v1 (canonical) and unversioned."""
        mock = FeatureDummyOCR()
        client = make_client(mock)
        for path in ("/extract-text", "/v1/extract-text"):
            response = client.post(path, files=jpeg_upload(image_bytes_factory))
            assert response.status_code == 200, f"{path} failed"

    def test_v1_is_canonical_in_schema(self):
        """Only /v1 paths appear in the OpenAPI schema; aliases are hidden."""
        mock = FeatureDummyOCR()
        client = make_client(mock)
        paths = client.get("/openapi.json").json()["paths"]
        assert "/v1/extract-text" in paths
        assert "/extract-text" not in paths

    def test_body_size_guard(self):
        """Requests with an oversized Content-Length are rejected up front."""
        from config.settings import settings

        mock = FeatureDummyOCR()
        client = make_client(mock)
        too_big = str((settings.MAX_REQUEST_BODY_MB + 1) * 1024 * 1024)
        response = client.post(
            "/extract-text",
            content=b"",
            headers={"Content-Length": too_big},
        )
        assert response.status_code == 413
        assert response.json()["detail"]["error_code"] == "REQUEST_TOO_LARGE"

    def test_in_memory_cache_is_default(self):
        """Without REDIS_URL, the OCR cache is the bounded in-memory LRU."""
        from utils.cache import InMemoryLRUCache, build_cache

        cache = build_cache()
        assert isinstance(cache, InMemoryLRUCache)

    async def test_redis_cache_fails_open(self, monkeypatch):
        """A dead Redis degrades to no-cache, it must not raise."""
        from utils.cache import RedisCache

        cache = RedisCache("redis://127.0.0.1:1/0", ttl_seconds=60)  # nothing listening
        assert await cache.get("missing") is None
        await cache.put("key", {"text": "x"})  # must not raise
