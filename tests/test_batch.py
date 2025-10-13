"""
Tests for batch OCR endpoint

These tests use a mocking strategy to avoid calling the real Google Vision API.
The OCRService is patched before importing the main module.
"""
import pytest
import importlib
import sys
import services.ocr_service as ocr_service_module


class DummyOCRService:
    """Mock OCRService that returns predefined responses"""
    
    def __init__(self, responses):
        """
        Args:
            responses: List of tuples (text, confidence, time_ms) to return sequentially
        """
        self._responses = responses
        self.call_count = 0
    
    def extract_text(self, image_content: bytes):
        """Return next response from the list"""
        response = self._responses[self.call_count % len(self._responses)]
        self.call_count += 1
        return response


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
        assert len(data["results"]) == 2
        
        # Check first result
        assert data["results"][0]["success"] is True
        assert data["results"][0]["text"] == "First image text"
        assert data["results"][0]["confidence"] == 0.95
        
        # Check second result
        assert data["results"][1]["success"] is True
        assert data["results"][1]["text"] == "Second image text"
        assert data["results"][1]["confidence"] == 0.88
    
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
        assert len(data["results"]) == 2
        
        # First result should be success
        assert data["results"][0]["success"] is True
        assert data["results"][0]["text"] == "Valid text"
        
        # Second result should be error
        assert data["results"][1]["success"] is False
        assert "error_code" in data["results"][1]
        assert "error_message" in data["results"][1]
    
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
        assert all(result["success"] is True for result in data["results"])
        assert data["results"][0]["text"] == "JPEG text"
        assert data["results"][1]["text"] == "PNG text"
        assert data["results"][2]["text"] == "GIF text"
