"""
Unit tests for FileValidator
"""
import pytest
from fastapi import UploadFile, HTTPException
from utils.validators import FileValidator
import io
from PIL import Image


class TestFileValidator:
    """Tests for file validation logic"""
    
    def create_mock_upload_file(
        self,
        filename: str = "test.jpg",
        content_type: str = "image/jpeg",
        size: int = 1024
    ) -> UploadFile:
        """Create a mock UploadFile for testing"""
        img = Image.new('RGB', (100, 100), color='white')
        img_bytes = io.BytesIO()
        img.save(img_bytes, format='JPEG')
        img_bytes.seek(0)
        
        return UploadFile(
            filename=filename,
            file=img_bytes,
            size=size,
            headers={"content-type": content_type}
        )
    
    @pytest.mark.asyncio
    async def test_valid_file_passes_validation(self):
        """Test that a valid JPEG file passes all validation checks"""
        upload_file = self.create_mock_upload_file()
        
        # Should not raise any exception
        content = await FileValidator.validate_file(upload_file)
        
        assert isinstance(content, bytes)
        assert len(content) > 0
    
    @pytest.mark.asyncio
    async def test_oversized_file_rejected(self):
        """Test that files exceeding size limit are rejected"""
        # 11MB file (exceeds 10MB limit)
        large_size = 11 * 1024 * 1024
        upload_file = self.create_mock_upload_file(size=large_size)
        
        with pytest.raises(HTTPException) as exc_info:
            await FileValidator.validate_file(upload_file)
        
        assert exc_info.value.status_code == 413
        assert "FILE_TOO_LARGE" in str(exc_info.value.detail)
    
    @pytest.mark.asyncio
    async def test_invalid_content_type_rejected(self):
        """Test that non-JPEG content types are rejected"""
        upload_file = self.create_mock_upload_file(
            filename="test.bin",
            content_type="application/octet-stream"
        )
        
        with pytest.raises(HTTPException) as exc_info:
            await FileValidator.validate_file(upload_file)
        
        assert exc_info.value.status_code == 400
        assert "INVALID_CONTENT_TYPE" in str(exc_info.value.detail)
    
    @pytest.mark.asyncio
    async def test_invalid_extension_rejected(self):
        """Test that files with invalid extensions are rejected"""
        upload_file = self.create_mock_upload_file(filename="test.exe")
        
        with pytest.raises(HTTPException) as exc_info:
            await FileValidator.validate_file(upload_file)
        
        # Should fail due to invalid extension
        assert exc_info.value.status_code == 400
    
    @pytest.mark.asyncio
    async def test_missing_extension_rejected(self):
        """Test that files without extensions are rejected"""
        upload_file = self.create_mock_upload_file(filename="testfile")
        
        with pytest.raises(HTTPException) as exc_info:
            await FileValidator.validate_file(upload_file)
        
        assert exc_info.value.status_code == 400
    
    @pytest.mark.asyncio
    async def test_corrupted_image_rejected(self):
        """Test that corrupted image data is rejected"""
        # Create upload file with invalid image data
        invalid_data = io.BytesIO(b"This is not valid image data")
        
        upload_file = UploadFile(
            filename="test.jpg",
            file=invalid_data,
            size=100,
            headers={"content-type": "image/jpeg"}
        )
        
        with pytest.raises(HTTPException) as exc_info:
            await FileValidator.validate_file(upload_file)
        
        assert exc_info.value.status_code == 400
        assert "CORRUPTED_IMAGE" in str(exc_info.value.detail)
    
    @pytest.mark.asyncio
    async def test_jpeg_uppercase_extension_accepted(self):
        """Test that .JPEG (uppercase) extension is accepted"""
        upload_file = self.create_mock_upload_file(filename="test.JPEG")
        
        # Should not raise exception
        content = await FileValidator.validate_file(upload_file)
        assert isinstance(content, bytes)
    
    @pytest.mark.asyncio
    async def test_jpg_extension_accepted(self):
        """Test that .jpg extension is accepted"""
        upload_file = self.create_mock_upload_file(filename="test.jpg")
        
        content = await FileValidator.validate_file(upload_file)
        assert isinstance(content, bytes)
