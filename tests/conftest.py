"""
Test configuration and shared fixtures for pytest
"""
import sys
import os
import pytest
from PIL import Image
import io
from fastapi.testclient import TestClient

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


def pytest_configure(config):
    """Configure pytest with custom markers"""
    config.addinivalue_line(
        "markers", "integration: marks tests as integration tests requiring external services"
    )
    config.addinivalue_line(
        "markers", "unit: marks tests as fast unit tests"
    )
    config.addinivalue_line(
        "markers", "slow: marks tests that are slow to execute"
    )


@pytest.fixture(scope="session")
def client():
    """
    Provide a TestClient for the FastAPI app.
    Session-scoped to avoid recreating for each test.

    The Vision client constructor is mocked so the suite runs without Google
    credentials. OCR calls against this client return errors (HTTP 500),
    which the endpoint tests already accept; mocked-OCR tests build their
    own app (see test_batch.py / test_features.py).
    """
    from unittest.mock import patch, MagicMock

    with patch("services.ocr_service.vision.ImageAnnotatorClient", MagicMock()):
        if 'main' in sys.modules:
            del sys.modules['main']
        from main import app
        yield TestClient(app)


@pytest.fixture
def image_bytes_factory():
    """
    Factory fixture to create image bytes in various formats.

    Usage:
        def test_something(image_bytes_factory):
            jpeg_bytes = image_bytes_factory("JPEG", size=(100, 100))
            png_bytes = image_bytes_factory("PNG")

    Args:
        fmt: Image format (JPEG, PNG, GIF, etc.)
        size: Tuple of (width, height), default (10, 10)
        color: Color name or RGB tuple, default "white"

    Returns:
        bytes: Image data in the specified format
    """
    def _factory(fmt: str = "JPEG", size=(10, 10), color="white"):
        img = Image.new('RGB', size, color=color)
        buffer = io.BytesIO()
        img.save(buffer, format=fmt)
        buffer.seek(0)
        return buffer.read()

    return _factory
