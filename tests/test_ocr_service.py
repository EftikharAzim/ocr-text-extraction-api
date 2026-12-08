"""
Unit tests for OCRService with mocked Google Vision API
"""
import pytest
from unittest.mock import Mock, patch
from google.cloud import vision
from services.ocr_service import OCRService
from exceptions.custom_exceptions import ServiceUnavailableError


class TestOCRService:
    """Tests for OCR service logic"""

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_pdf_preserves_page_count_from_vision(self, mock_client):
        mock_client.return_value.batch_annotate_files.return_value = (
            vision.BatchAnnotateFilesResponse(responses=[
                vision.AnnotateFileResponse(
                    total_pages=6,
                    responses=[
                        vision.AnnotateImageResponse(
                            full_text_annotation=vision.TextAnnotation(text="First page"),
                            context=vision.ImageAnnotationContext(page_number=1),
                        ),
                    ],
                ),
            ])
        )

        result = await OCRService().extract_text_from_pdf(b"%PDF-1.4")

        assert result.total_pages == 6
        assert result.pages[0].page == 1
        assert result.text == "First page"
        assert result.is_complete is False

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_service_initialization_success(self, mock_client):
        """Test that OCRService initializes successfully"""
        service = OCRService()
        assert service.client is not None
        mock_client.assert_called_once()

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_service_initialization_failure(self, mock_client):
        """Test that initialization failure is handled properly"""
        mock_client.side_effect = Exception("Failed to initialize")

        with pytest.raises(Exception) as exc_info:
            OCRService()

        assert "Failed to initialize" in str(exc_info.value)

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_extract_text_success(self, mock_client):
        """Test successful text extraction"""
        # Setup mock response
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Sample extracted text"
        mock_response.full_text_annotation.pages = []

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        result = await service.extract_text(b"fake_image_data")

        assert result.text == "Sample extracted text"
        assert isinstance(result.confidence, float)
        assert 0.0 <= result.confidence <= 1.0
        assert result.processing_time_ms >= 0
        assert isinstance(result.processing_time_ms, int)
        assert result.cache_hit is False

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_extract_text_no_text_found(self, mock_client):
        """Test when no text is detected in image"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation = None

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        result = await service.extract_text(b"fake_image_data")

        assert result.text == ""
        assert result.confidence == 0.0
        assert result.processing_time_ms >= 0

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_extract_text_api_quota_error(self, mock_client):
        """Test that quota errors raise ServiceUnavailableError"""
        mock_response = Mock()
        mock_response.error.message = "Quota exceeded for Vision API"

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()

        with pytest.raises(ServiceUnavailableError) as exc_info:
            await service.extract_text(b"fake_image_data")

        assert "Quota exceeded" in str(exc_info.value)

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_extract_text_api_unavailable_error(self, mock_client):
        """Test that unavailable errors raise ServiceUnavailableError"""
        mock_response = Mock()
        mock_response.error.message = "Service temporarily unavailable"

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()

        with pytest.raises(ServiceUnavailableError):
            await service.extract_text(b"fake_image_data")

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_extract_text_generic_api_error(self, mock_client):
        """Test that generic API errors are raised as exceptions"""
        mock_response = Mock()
        mock_response.error.message = "Some other API error"

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()

        with pytest.raises(Exception) as exc_info:
            await service.extract_text(b"fake_image_data")

        assert "Some other API error" in str(exc_info.value)

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_extract_text_exception_during_processing(self, mock_client):
        """Test that exceptions during processing are properly caught"""
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.side_effect = Exception("Network error")

        service = OCRService()

        with pytest.raises(Exception) as exc_info:
            await service.extract_text(b"fake_image_data")

        assert "OCR processing failed" in str(exc_info.value)

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_calculate_confidence_with_page_data(self, mock_client):
        """Test confidence calculation with page-level data"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Test"

        # Mock page with confidence
        mock_page = Mock()
        mock_page.confidence = 0.95
        mock_response.full_text_annotation.pages = [mock_page]

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        result = await service.extract_text(b"fake_image_data")

        assert result.confidence == 0.95

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_calculate_confidence_multiple_pages(self, mock_client):
        """Test confidence calculation averages multiple pages"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Test"

        # Mock multiple pages
        mock_page1 = Mock()
        mock_page1.confidence = 0.90
        mock_page2 = Mock()
        mock_page2.confidence = 0.80
        mock_response.full_text_annotation.pages = [mock_page1, mock_page2]

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        result = await service.extract_text(b"fake_image_data")

        # Should be average: (0.90 + 0.80) / 2 = 0.85
        assert result.confidence == 0.85

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_calculate_confidence_no_pages(self, mock_client):
        """Test confidence calculation with no page data"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Test"
        mock_response.full_text_annotation.pages = []

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        result = await service.extract_text(b"fake_image_data")

        # Should fallback to 0.0 when no confidence data
        assert result.confidence >= 0.0

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_cache_hit_on_repeat_extraction(self, mock_client):
        """Second extraction of the same image is served from cache"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Cached text"
        mock_response.full_text_annotation.pages = []

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        first = await service.extract_text(b"same_image")
        second = await service.extract_text(b"same_image")

        assert first.cache_hit is False
        assert second.cache_hit is True
        assert second.text == "Cached text"
        # Vision API was only called once
        assert mock_instance.document_text_detection.call_count == 1

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_cache_is_bounded(self, mock_client):
        """Cache evicts oldest entries beyond CACHE_MAX_ENTRIES"""
        from config.settings import settings

        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "x"
        mock_response.full_text_annotation.pages = []

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        for i in range(settings.CACHE_MAX_ENTRIES + 10):
            await service.extract_text(f"image_{i}".encode())

        assert len(service.cache) <= settings.CACHE_MAX_ENTRIES

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_sparse_mode_uses_text_detection(self, mock_client):
        """mode='sparse' routes to text_detection instead of document_text_detection"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Sign text"
        mock_response.full_text_annotation.pages = []

        mock_instance = mock_client.return_value
        mock_instance.text_detection.return_value = mock_response

        service = OCRService()
        result = await service.extract_text(b"sign_image", mode="sparse")

        assert result.text == "Sign text"
        mock_instance.text_detection.assert_called_once()
        mock_instance.document_text_detection.assert_not_called()

    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    async def test_language_hints_passed_to_vision(self, mock_client):
        """Language hints are forwarded as image_context"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Text"
        mock_response.full_text_annotation.pages = []

        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response

        service = OCRService()
        await service.extract_text(b"image", languages=["en", "bn"])

        _, kwargs = mock_instance.document_text_detection.call_args
        assert kwargs.get("image_context") == {"language_hints": ["en", "bn"]}
