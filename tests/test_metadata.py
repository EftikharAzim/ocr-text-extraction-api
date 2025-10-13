"""
Tests for image metadata extraction utility
"""
import pytest
from utils.processing import extract_image_metadata
from PIL import Image
from PIL.ExifTags import TAGS
import io


@pytest.mark.unit
class TestImageMetadata:
    """Tests for extract_image_metadata function"""
    
    def test_basic_metadata(self, image_bytes_factory):
        """Test extraction of basic image metadata"""
        image_bytes = image_bytes_factory('JPEG', size=(100, 200), color='blue')
        
        metadata = extract_image_metadata(image_bytes, filename='test.jpg')
        
        # Check basic fields
        assert metadata['file_size'] == len(image_bytes)
        assert metadata['format'] == 'JPEG'
        assert metadata['width'] == 100
        assert metadata['height'] == 200
        assert metadata['mode'] == 'RGB'
        assert 'sha256' in metadata
        assert len(metadata['sha256']) == 64  # SHA256 is 64 hex chars
    
    def test_metadata_different_formats(self, image_bytes_factory):
        """Test metadata extraction for different image formats"""
        formats = ['JPEG', 'PNG', 'GIF']
        
        for fmt in formats:
            image_bytes = image_bytes_factory(fmt, size=(50, 75))
            metadata = extract_image_metadata(image_bytes, filename=f'test.{fmt.lower()}')
            
            assert metadata['format'] == fmt, f"Wrong format for {fmt}"
            assert metadata['width'] == 50, f"Wrong width for {fmt}"
            assert metadata['height'] == 75, f"Wrong height for {fmt}"
    
    def test_metadata_with_dpi(self):
        """Test metadata extraction with DPI information"""
        # Create image with specific DPI
        img = Image.new('RGB', (100, 100), color='white')
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG', dpi=(300, 300))
        buffer.seek(0)
        image_bytes = buffer.read()
        
        metadata = extract_image_metadata(image_bytes, filename='high_res.jpg')
        
        # DPI might be stored in EXIF or image info
        assert 'dpi' in metadata
        # DPI could be (300, 300) or (300.0, 300.0)
        if metadata['dpi']:
            assert metadata['dpi'][0] in (300, 300.0)
    
    def test_metadata_sha256_uniqueness(self, image_bytes_factory):
        """Test that different images produce different SHA256 hashes"""
        image1 = image_bytes_factory('JPEG', size=(50, 50), color='red')
        image2 = image_bytes_factory('JPEG', size=(50, 50), color='blue')
        
        meta1 = extract_image_metadata(image1, filename='red.jpg')
        meta2 = extract_image_metadata(image2, filename='blue.jpg')
        
        # Different content should produce different hashes
        assert meta1['sha256'] != meta2['sha256']
    
    def test_metadata_sha256_consistency(self, image_bytes_factory):
        """Test that the same image produces the same SHA256 hash"""
        image_bytes = image_bytes_factory('JPEG', size=(75, 75))
        
        meta1 = extract_image_metadata(image_bytes, filename='test.jpg')
        meta2 = extract_image_metadata(image_bytes, filename='same.jpg')
        
        # Same bytes should produce same hash regardless of filename
        assert meta1['sha256'] == meta2['sha256']
    
    def test_metadata_with_corrupted_image(self):
        """Test metadata extraction with corrupted/invalid image data"""
        invalid_bytes = b'this is not an image'
        
        # The function catches exceptions and returns metadata with 'error' field
        metadata = extract_image_metadata(invalid_bytes, filename='bad.jpg')
        
        # Should have basic fields like file_size and sha256
        assert 'file_size' in metadata
        assert 'sha256' in metadata
        # Should have an error field
        assert 'error' in metadata
    
    def test_metadata_fields_present(self, image_bytes_factory):
        """Test that all expected metadata fields are present"""
        image_bytes = image_bytes_factory('PNG', size=(120, 80))
        metadata = extract_image_metadata(image_bytes, filename='test.png')
        
        # Required fields that should always be present
        required_fields = ['file_size', 'sha256', 'format', 'mode', 'width', 'height']
        for field in required_fields:
            assert field in metadata, f"Missing required field: {field}"
        
        # DPI, exif, gps may or may not be present depending on image
        # Just verify no error occurred
        assert 'error' not in metadata

