"""
Tests for batch OCR endpoint

These tests use a mocking strategy to avoid calling the real Google Vision API.
The OCRService is patched before importing the main module.

Note: the batch endpoint processes images CONCURRENTLY, so which mocked
response lands on which image is not deterministic — assertions on mixed
result sets compare as sets, not by index. Result *order* in the response
always matches upload order (asyncio.gather preserves it).
"""
import pytest
import importlib
import sys
import services.ocr_service as ocr_service_module
from services.ocr_service import OCRResult


class DummyOCRService:
    """Mock OCRService that returns predefined responses"""

    def __init__(self, responses):
        """
        Args:
            responses: List of tuples (text, confidence, time_ms) to return sequentially
        """
        self._responses = responses
        self.call_count = 0

    async def extract_text(self, image_content: bytes, languages=None,
                           mode="document", include_blocks=False):
        """Return next response from the list as an OCRResult"""
        text, confidence, time_ms = self._responses[self.call_count % len(self._responses)]
        self.call_count += 1
        return OCRResult(text=text, confidence=confidence, processing_time_ms=time_ms)


def prepare_app_with_mock_ocr(mock_ocr):
    """
    Patch OCRService and reimport main module to use the mock.
    This is necessary because main.py creates the OCRService instance at import time.

    Args:
        mock_ocr: DummyOCRService instance to use

    Returns:
        The mocked ocr_service instance from main module
    """
    ocr_service_module.OCRService = lambda: mock_ocr

    # Force reimport of main to use the patched OCRService
    if 'main' in sys.modules:
        del sys.modules['main']

    main = importlib.import_module('main')
    return main.ocr_service


@pytest.mark.unit
class TestBatchEndpoint:
    """Tests for /extract-text/batch endpoint"""

    def test_batch_two_images_success(self, image_bytes_factory):
        """Test successful batch processing of 2 images"""
        # Mock OCR responses
        mock_ocr = DummyOCRService([
            ("First image text", 0.95, 100),
            ("Second image text", 0.88, 120),
        ])
        prepare_app_with_mock_ocr(mock_ocr)

        # Prepare test files
        img_bytes = image_bytes_factory('JPEG', size=(50, 50))
        files = [
            ("images", ("image1.jpg", img_bytes, "image/jpeg")),
            ("images", ("image2.jpg", img_bytes, "image/jpeg")),
        ]

        # Make request
        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)

        response = client.post("/extract-text/batch", files=files)

        # Assertions
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["total_images"] == 2
        assert data["successful"] == 2
        assert data["failed"] == 0
        assert len(data["results"]) == 2

        assert all(r["success"] is True for r in data["results"])
        # Concurrent processing: response order matches upload order, but which
        # mocked response lands on which image is not deterministic.
        texts = {r["text"] for r in data["results"]}
        assert texts == {"First image text", "Second image text"}
        confidences = {r["confidence"] for r in data["results"]}
        assert confidences == {0.95, 0.88}
        # Results carry the original filenames, in upload order
        assert [r["filename"] for r in data["results"]] == ["image1.jpg", "image2.jpg"]

    def test_batch_mixed_success_and_error(self, image_bytes_factory):
        """Test batch processing with one valid and one invalid file"""
        # Mock OCR for valid file
        mock_ocr = DummyOCRService([("Valid text", 0.92, 110)])
        prepare_app_with_mock_ocr(mock_ocr)

        # Prepare files: one valid, one invalid (wrong content type)
        img_bytes = image_bytes_factory('JPEG', size=(50, 50))
        files = [
            ("images", ("valid.jpg", img_bytes, "image/jpeg")),
            ("images", ("invalid.txt", b"not an image", "text/plain")),
        ]

        # Make request
        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)

        response = client.post("/extract-text/batch", files=files)

        # Assertions
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True  # Batch endpoint returns success even with partial errors
        assert data["total_images"] == 2
        assert data["successful"] == 1
        assert data["failed"] == 1
        assert len(data["results"]) == 2

        # First result should be success (gather preserves upload order)
        assert data["results"][0]["success"] is True
        assert data["results"][0]["text"] == "Valid text"

        # Second result should be error
        assert data["results"][1]["success"] is False
        assert "error_code" in data["results"][1]
        assert "error_message" in data["results"][1]
        assert data["results"][1]["filename"] == "invalid.txt"

    def test_batch_exceeds_size_limit(self, image_bytes_factory):
        """Test batch processing with more than 5 images (max limit)"""
        mock_ocr = DummyOCRService([("Text", 0.9, 100)])
        prepare_app_with_mock_ocr(mock_ocr)

        # Prepare 6 files (exceeds limit of 5)
        img_bytes = image_bytes_factory('JPEG', size=(30, 30))
        files = [
            ("images", (f"image{i}.jpg", img_bytes, "image/jpeg"))
            for i in range(6)
        ]

        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)

        response = client.post("/extract-text/batch", files=files)

        # Should reject the request
        assert response.status_code == 400
        data = response.json()
        # HTTPException returns detail field
        assert "detail" in data
        # Detail should contain error information
        if isinstance(data["detail"], dict):
            assert "error_message" in data["detail"]

    def test_batch_empty_request(self):
        """Test batch processing with no images"""
        mock_ocr = DummyOCRService([])
        prepare_app_with_mock_ocr(mock_ocr)

        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)

        # Send request with no files - FastAPI should reject with 422
        response = client.post("/extract-text/batch", files=[])

        # FastAPI validation error for missing required field
        assert response.status_code == 422

    def test_batch_all_errors(self, image_bytes_factory):
        """Test batch processing where all files are invalid"""
        mock_ocr = DummyOCRService([])  # Won't be called
        prepare_app_with_mock_ocr(mock_ocr)

        # All invalid files
        files = [
            ("images", ("bad1.txt", b"not image", "text/plain")),
            ("images", ("bad2.exe", b"executable", "application/octet-stream")),
        ]

        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)

        response = client.post("/extract-text/batch", files=files)

        # Batch endpoint should still return 200 with error results
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True  # Batch endpoint always returns success=True
        assert data["total_images"] == 2
        assert data["successful"] == 0
        assert data["failed"] == 2
        assert len(data["results"]) == 2

        # All results should be errors
        assert all(result["success"] is False for result in data["results"])

    def test_batch_mixed_formats(self, image_bytes_factory):
        """Test batch processing with different valid image formats"""
        mock_ocr = DummyOCRService([
            ("JPEG text", 0.9, 100),
            ("PNG text", 0.85, 110),
            ("GIF text", 0.88, 105),
        ])
        prepare_app_with_mock_ocr(mock_ocr)

        # Different formats
        jpeg_bytes = image_bytes_factory('JPEG', size=(50, 50))
        png_bytes = image_bytes_factory('PNG', size=(50, 50))
        gif_bytes = image_bytes_factory('GIF', size=(50, 50))

        files = [
            ("images", ("test.jpg", jpeg_bytes, "image/jpeg")),
            ("images", ("test.png", png_bytes, "image/png")),
            ("images", ("test.gif", gif_bytes, "image/gif")),
        ]

        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)

        response = client.post("/extract-text/batch", files=files)

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["total_images"] == 3
        assert data["successful"] == 3
        assert all(result["success"] is True for result in data["results"])
        # Concurrent processing: compare as a set (see module docstring)
        texts = {r["text"] for r in data["results"]}
        assert texts == {"JPEG text", "PNG text", "GIF text"}

    def test_batch_rate_limited(self, image_bytes_factory):
        """The batch endpoint enforces its own rate limit"""
        from config.settings import settings

        mock_ocr = DummyOCRService([("Text", 0.9, 100)])
        prepare_app_with_mock_ocr(mock_ocr)

        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)

        img_bytes = image_bytes_factory('JPEG', size=(30, 30))
        limit = int(settings.BATCH_RATE_LIMIT.split("/")[0])

        status_codes = []
        for i in range(limit + 1):
            files = [("images", (f"img{i}.jpg", img_bytes, "image/jpeg"))]
            response = client.post("/extract-text/batch", files=files)
            status_codes.append(response.status_code)

        assert status_codes[-1] == 429, (
            f"Expected request {limit + 1} to be rate limited, got {status_codes}"
        )
