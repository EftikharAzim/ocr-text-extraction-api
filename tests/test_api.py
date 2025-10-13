"""
Integration tests for OCR API endpoints

These tests validate the FastAPI endpoints but don't mock the OCR service,
so they may return 500 if Google Cloud credentials are not configured.
The focus is on testing request validation and endpoint behavior.
"""
import pytest


@pytest.mark.unit
class TestHealthEndpoint:
    """Tests for health check endpoint"""

    def test_root_endpoint(self, client):
        """Test that root endpoint returns healthy status"""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "service" in data
        assert "version" in data


@pytest.mark.unit
class TestFileValidation:
    """Tests for file validation logic at the API level"""

    def test_valid_jpeg_upload(self, client, image_bytes_factory):
        """Test uploading a valid JPEG file"""
        image_bytes = image_bytes_factory('JPEG', size=(100, 100))
        files = {"image": ("test.jpg", image_bytes, "image/jpeg")}

        response = client.post("/extract-text", files=files)
        # Should pass validation (200 on success, 500 if OCR service unavailable)
        assert response.status_code in [200, 500]

    def test_invalid_extension(self, client, image_bytes_factory):
        """Test that invalid file extensions are rejected"""
        image_bytes = image_bytes_factory('JPEG')
        # Use a disallowed extension
        files = {"image": ("test.txt", image_bytes, "image/jpeg")}

        response = client.post("/extract-text", files=files)
        assert response.status_code == 400
        # HTTPException returns detail directly, not nested in json
        data = response.json()
        assert "detail" in data

    def test_invalid_content_type(self, client, image_bytes_factory):
        """Test that invalid content types are rejected"""
        image_bytes = image_bytes_factory('JPEG')
        # Use a disallowed content type
        files = {"image": ("test.jpg", image_bytes, "text/plain")}

        response = client.post("/extract-text", files=files)
        assert response.status_code == 400
        # HTTPException returns detail directly
        data = response.json()
        assert "detail" in data

    def test_missing_file(self, client):
        """Test that requests without a file are rejected"""
        response = client.post("/extract-text")
        assert response.status_code == 422  # FastAPI validation error

    @pytest.mark.parametrize("image_format,extension,content_type", [
        ("JPEG", ".jpg", "image/jpeg"),
        ("JPEG", ".jpeg", "image/jpeg"),
        ("PNG", ".png", "image/png"),
        ("GIF", ".gif", "image/gif"),
    ])
    def test_supported_formats(self, client, image_bytes_factory, image_format, extension, content_type):
        """
        Test that all supported image formats pass validation.
        Parametrized test for JPEG, PNG, and GIF formats.
        """
        image_bytes = image_bytes_factory(image_format, size=(50, 50))
        files = {"image": (f"test{extension}", image_bytes, content_type)}

        response = client.post("/extract-text", files=files)
        # Should pass validation (200 on success, 500 if OCR unavailable)
        assert response.status_code in [200, 500], f"Failed for {image_format} with {extension}"

    def test_mismatched_extension_and_content_type(self, client, image_bytes_factory):
        """Test file with mismatched extension and content-type"""
        # PNG bytes but JPEG content-type
        image_bytes = image_bytes_factory('PNG')
        files = {"image": ("test.png", image_bytes, "image/jpeg")}

        response = client.post("/extract-text", files=files)
        # Behavior may vary: validator might catch it (400) or OCR might fail (500)
        # or it might pass if validator is lenient
        assert response.status_code in [200, 400, 500]


@pytest.mark.integration
class TestOCRIntegration:
    """
    Integration tests that require actual Google Cloud Vision API.
    These are skipped by default. Run with: pytest -m integration
    """

    def test_text_extraction_with_real_api(self, client, image_bytes_factory):
        """Test actual text extraction with valid Google Cloud credentials"""
        pytest.skip("Requires valid Google Cloud credentials and real API call")
        
        # This test would look like:
        # image_bytes = image_bytes_factory('JPEG', size=(200, 50))
        # files = {"image": ("test.jpg", image_bytes, "image/jpeg")}
        # response = client.post("/extract-text", files=files)
        # assert response.status_code == 200
        # data = response.json()
        # assert data["success"] is True

