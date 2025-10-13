import time
from google.cloud import vision
from typing import Tuple
from config import settings
from exceptions.custom_exceptions import ServiceUnavailableError
from logger import logger
from functools import lru_cache
import hashlib

class OCRService:
    """
    Handles Google Cloud Vision API integration
    """
    def __init__(self):
        """Initialize Vision API client"""
        try:
            self.client = vision.ImageAnnotatorClient()
            self.cache = {}
            logger.info("Vision API client initialized successfully")

        except Exception as e:
            logger.error(f"Failed to initialize Vision API client: {e}")
            raise

    def extract_text(self, image_content: bytes) -> Tuple[str, float, int]:
        """
        Extract text from image using Vision API
        
        Args:
            image_content: Raw image bytes (already validated)
        
        Returns:
            Tuple of (extracted_text, confidence, processing_time_ms)
        """

        logger.debug("Checking cache for existing OCR result")
        # Check if result is cached
        image_hash = hashlib.sha256(image_content).hexdigest()
        if image_hash in self.cache:
            logger.debug("Cache hit for OCR extraction")
            cached_image = self.cache[image_hash]
            return cached_image['extracted_text'], cached_image['confidence'], cached_image['processing_time_ms']

        start_time = time.time()
        logger.debug(f"Starting OCR extraction for image of size: {len(image_content)} bytes")

        try:
            image = vision.Image(content=image_content)
            logger.debug("Sending request to Google Vision API")
            response = self.client.document_text_detection(image=image)
            
            processing_time_ms = int((time.time() - start_time) * 1000)
            logger.debug(f"Received response from Vision API in {processing_time_ms}ms")
            
            # Check for API errors
            # response.error can be None or empty
            if hasattr(response, 'error') and getattr(response.error, 'message', None):
                error_msg = response.error.message.lower()
                logger.error(f"Vision API error: {response.error.message}")
                # Classify error types
                if any(keyword in error_msg for keyword in ['quota', 'limit', 'unavailable']):
                    raise ServiceUnavailableError(f"Vision API unavailable: {response.error.message}")
                else:
                    raise Exception(f"Vision API error: {response.error.message}")

            texts = response.full_text_annotation
            if not texts:
                logger.warning("No text detected in image")
                return "", 0.0, processing_time_ms
            
            extracted_text = response.full_text_annotation.text if response.full_text_annotation else ""
            confidence = self._calculate_confidence(response)
            logger.debug(f"Extracted {len(extracted_text)} characters with confidence {confidence:.2f}")

            self.cache[image_hash] = {
                'extracted_text': extracted_text,
                'confidence': confidence,
                'processing_time_ms': processing_time_ms
            }
            return extracted_text, confidence, processing_time_ms

        except ServiceUnavailableError:
            logger.error("Vision API service is unavailable")
            raise
        
        except Exception as e:
            processing_time_ms = int((time.time() - start_time) * 1000)
            logger.error(f"OCR processing failed after {processing_time_ms}ms: {str(e)}")
            raise Exception(f"OCR processing failed: {str(e)}")

    def _calculate_confidence(self, response) -> float:
        """
        Calculate confidence from Vision API response
        """
        logger.debug("Calculating confidence from Vision API response")
        try:
            pages = response.full_text_annotation.pages
            
            if not pages:
                return 0.0
            
            # Calculate average confidence across all pages
            total_confidence = 0.0
            page_count = 0
            
            for page in pages:
                if hasattr(page, 'confidence') and page.confidence > 0:
                    total_confidence += page.confidence
                    page_count += 1
            
            if page_count > 0:
                avg_confidence = total_confidence / page_count
                return round(avg_confidence, 2)
            
            # Fallback: If no page confidence, check blocks
            # (Some responses don't have page confidence but have block confidence)
            block_confidences = []
            for page in pages:
                for block in page.blocks:
                    if hasattr(block, 'confidence') and block.confidence > 0:
                        block_confidences.append(block.confidence)
            
            if block_confidences:
                avg_confidence = sum(block_confidences) / len(block_confidences)
                return round(avg_confidence, 2)
            
            # If still no confidence data, text was detected but no confidence available
            # use default threshold
            return settings.DEFAULT_OCR_CONFIDENCE_THRESHOLD
            
        except Exception as e:
            # If confidence calculation fails, don't fail the whole request
            logger.warning(f"Confidence calculation failed: {e}. Defaulting to {settings.DEFAULT_OCR_CONFIDENCE_THRESHOLD}")
            return settings.DEFAULT_OCR_CONFIDENCE_THRESHOLD