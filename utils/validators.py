from fastapi import UploadFile, HTTPException
from PIL import Image
import io
from config.settings import settings
from logger import logger


class FileValidator:
    """
    Validates uploaded files for security and format compliance

    Validation checks:
    1. Content-Length header
    2. Content-Type header
    3. File extension
    4. Read file bytes
    5. PIL image verification
    6. Size re-check
    """

    MAX_FILE_SIZE_BYTES = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    ALLOWED_CONTENT_TYPES = settings.ALLOWED_CONTENT_TYPES
    ALLOWED_EXTENSIONS = settings.ALLOWED_EXTENSIONS

    @staticmethod
    async def validate_file(file: UploadFile) -> bytes:
        """
        Validate uploaded file and return content bytes

        Args:
            file: FastAPI UploadFile object

        Returns:
            bytes: Validated file content

        Raises:
            HTTPException: If validation fails
        """
        logger.debug(f"Starting validation for file: {file.filename}")

        # Check 1: File size via Content-Length header (fastest check, no I/O needed)
        if file.size and file.size > FileValidator.MAX_FILE_SIZE_BYTES:
            logger.warning(f"File size {file.size} exceeds limit via Content-Length header")
            raise HTTPException(
                status_code=413,  # Payload Too Large
                detail={
                    "success": False,
                    "error_message": f"File size {file.size} bytes exceeds {settings.MAX_FILE_SIZE_MB}MB limit.",
                    "error_code": "FILE_TOO_LARGE"
                }
            )

        # Check 2: Content-Type header
        if file.content_type not in FileValidator.ALLOWED_CONTENT_TYPES:
            logger.warning(f"Invalid content type: {file.content_type}")
            raise HTTPException(
                status_code=400,  # Bad Request
                detail={
                    "success": False,
                    "error_message": f"Invalid content type: {file.content_type}. Only {FileValidator.ALLOWED_CONTENT_TYPES} images are allowed.",
                    "error_code": "INVALID_CONTENT_TYPE"
                }
            )

        # Check 3: File extension
        filename = file.filename or ""
        file_extension = filename.lower().split('.')[-1] if '.' in filename else ''
        if f".{file_extension}" not in FileValidator.ALLOWED_EXTENSIONS:
            logger.warning(f"Invalid file extension: .{file_extension}")
            raise HTTPException(
                status_code=400,  # Bad Request
                detail={
                    "success": False,
                    "error_message": f"Invalid file extension: .{file_extension}. Only {FileValidator.ALLOWED_EXTENSIONS} images are allowed.",
                    "error_code": "INVALID_FILE_EXTENSION"
                }
            )

        # Check 4: Read file content
        try:
            content = await file.read()
            logger.debug(f"Successfully read {len(content)} bytes from file")
        except Exception as e:
            logger.error(f"Failed to read file content: {e}")
            raise HTTPException(
                status_code=400,  # Bad Request
                detail={
                    "success": False,
                    "error_message": f"Failed to read file content: {str(e)}",
                    "error_code": "FILE_READ_ERROR"
                }
            )

        # Check 5: Verify actual image format using Pillow (headers can be faked)
        try:
            image = Image.open(io.BytesIO(content))
            if image.format not in settings.ALLOWED_IMAGE_FORMATS:
                logger.warning(f"Invalid image format detected: {image.format}")
                raise HTTPException(
                    status_code=400,  # Bad Request
                    detail={
                        "success": False,
                        "error_message": f"Invalid image format: {image.format}. Only {settings.ALLOWED_IMAGE_FORMATS} images are allowed.",
                        "error_code": "INVALID_IMAGE_FORMAT"
                    }
                )

            image.verify()  # Verify image is not corrupted
            logger.debug(f"Image format verified: {image.format}")

        except HTTPException:
            raise  # Re-raise our own exceptions

        except Exception as e:
            logger.error(f"Image validation failed: {e}")
            raise HTTPException(
                status_code=400,  # Bad Request
                detail={
                    "success": False,
                    "error_message": f"Invalid or corrupted image: {str(e)}",
                    "error_code": "CORRUPTED_IMAGE"
                }
            )

        # Check 6: Re-check size after reading (Content-Length can be faked)
        actual_size = len(content)
        if actual_size > FileValidator.MAX_FILE_SIZE_BYTES:
            logger.warning(f"Actual file size {actual_size} exceeds limit")
            raise HTTPException(
                status_code=413,  # Payload Too Large
                detail={
                    "success": False,
                    "error_message": f"Actual file size {actual_size} bytes exceeds {settings.MAX_FILE_SIZE_MB}MB limit.",
                    "error_code": "FILE_TOO_LARGE"
                }
            )

        logger.debug("File validation completed successfully")
        return content

    MAX_PDF_SIZE_BYTES = settings.MAX_PDF_SIZE_MB * 1024 * 1024

    @staticmethod
    async def validate_pdf(file: UploadFile) -> bytes:
        """
        Validate an uploaded PDF and return its content bytes.

        Checks: size (header and actual), content type, extension,
        and the %PDF magic bytes (headers can be faked).
        """
        logger.debug(f"Starting PDF validation for file: {file.filename}")

        if file.size and file.size > FileValidator.MAX_PDF_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail={
                    "success": False,
                    "error_message": f"File size {file.size} bytes exceeds {settings.MAX_PDF_SIZE_MB}MB limit.",
                    "error_code": "FILE_TOO_LARGE"
                }
            )

        if file.content_type not in ("application/pdf", "application/x-pdf"):
            raise HTTPException(
                status_code=400,
                detail={
                    "success": False,
                    "error_message": f"Invalid content type: {file.content_type}. Only application/pdf is allowed.",
                    "error_code": "INVALID_CONTENT_TYPE"
                }
            )

        filename = file.filename or ""
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=400,
                detail={
                    "success": False,
                    "error_message": "Invalid file extension. Only .pdf files are allowed.",
                    "error_code": "INVALID_FILE_EXTENSION"
                }
            )

        try:
            content = await file.read()
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail={
                    "success": False,
                    "error_message": f"Failed to read file content: {str(e)}",
                    "error_code": "FILE_READ_ERROR"
                }
            )

        if not content.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail={
                    "success": False,
                    "error_message": "File is not a valid PDF (missing %PDF header).",
                    "error_code": "INVALID_PDF"
                }
            )

        if len(content) > FileValidator.MAX_PDF_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail={
                    "success": False,
                    "error_message": f"Actual file size {len(content)} bytes exceeds {settings.MAX_PDF_SIZE_MB}MB limit.",
                    "error_code": "FILE_TOO_LARGE"
                }
            )

        logger.debug("PDF validation completed successfully")
        return content
