"""
Unit tests for OCRService with mocked Google Vision API
"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from services.ocr_service import OCRService
from exceptions.custom_exceptions import ServiceUnavailableError


class TestOCRService:
    """Tests for OCR service logic"""
    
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
    def test_extract_text_success(self, mock_client):
        """Test successful text extraction"""
        # Setup mock response
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Sample extracted text"
        mock_response.full_text_annotation.pages = []
        
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response
        
        service = OCRService()
        text, confidence, time = service.extract_text(b"fake_image_data")
        
        assert text == "Sample extracted text"
        assert isinstance(confidence, float)
        assert 0.0 <= confidence <= 1.0
        assert time >= 0  # Can be 0 for very fast mocked operations
        assert isinstance(time, int)
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_extract_text_no_text_found(self, mock_client):
        """Test when no text is detected in image"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation = None
        
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response
        
        service = OCRService()
        text, confidence, time = service.extract_text(b"fake_image_data")
        
        assert text == ""
        assert confidence == 0.0
        assert time >= 0  # Can be 0 for very fast mocked operations
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_extract_text_api_quota_error(self, mock_client):
        """Test that quota errors raise ServiceUnavailableError"""
        mock_response = Mock()
        mock_response.error.message = "Quota exceeded for Vision API"
        
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response
        
        service = OCRService()
        
        with pytest.raises(ServiceUnavailableError) as exc_info:
            service.extract_text(b"fake_image_data")
        
        assert "Quota exceeded" in str(exc_info.value)
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_extract_text_api_unavailable_error(self, mock_client):
        """Test that unavailable errors raise ServiceUnavailableError"""
        mock_response = Mock()
        mock_response.error.message = "Service temporarily unavailable"
        
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response
        
        service = OCRService()
        
        with pytest.raises(ServiceUnavailableError):
            service.extract_text(b"fake_image_data")
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_extract_text_generic_api_error(self, mock_client):
        """Test that generic API errors are raised as exceptions"""
        mock_response = Mock()
        mock_response.error.message = "Some other API error"
        
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response
        
        service = OCRService()
        
        with pytest.raises(Exception) as exc_info:
            service.extract_text(b"fake_image_data")
        
        assert "Some other API error" in str(exc_info.value)
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_extract_text_exception_during_processing(self, mock_client):
        """Test that exceptions during processing are properly caught"""
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.side_effect = Exception("Network error")
        
        service = OCRService()
        
        with pytest.raises(Exception) as exc_info:
            service.extract_text(b"fake_image_data")
        
        assert "OCR processing failed" in str(exc_info.value)
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_calculate_confidence_with_page_data(self, mock_client):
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
        text, confidence, time = service.extract_text(b"fake_image_data")
        
        assert confidence == 0.95
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_calculate_confidence_multiple_pages(self, mock_client):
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
        text, confidence, time = service.extract_text(b"fake_image_data")
        
        # Should be average: (0.90 + 0.80) / 2 = 0.85
        assert confidence == 0.85
    
    @patch('services.ocr_service.vision.ImageAnnotatorClient')
    def test_calculate_confidence_no_pages(self, mock_client):
        """Test confidence calculation with no page data"""
        mock_response = Mock()
        mock_response.error.message = ""
        mock_response.full_text_annotation.text = "Test"
        mock_response.full_text_annotation.pages = []
        
        mock_instance = mock_client.return_value
        mock_instance.document_text_detection.return_value = mock_response
        
        service = OCRService()
        text, confidence, time = service.extract_text(b"fake_image_data")
        
        # Should fallback to 0.0 when no confidence data
        assert confidence >= 0.0
