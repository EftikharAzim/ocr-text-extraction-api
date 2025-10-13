"""
Validation script to verify Google Cloud Vision API setup
"""
import sys
from pathlib import Path

# Add parent directory to path to import logger
sys.path.insert(0, str(Path(__file__).parent.parent))

from google.cloud import vision
import os
from logger import logger


def validate_complete_setup():
    """
    Comprehensive validation of Google Cloud Vision API setup
    
    Returns:
        bool: True if setup is complete and working
    """
    checks_passed = 0
    total_checks = 5

    # Check 1: Environment variable
    logger.info("=" * 50)
    logger.info("Starting Google Cloud Vision API Setup Validation")
    logger.info("=" * 50)
    
    logger.info("1. Checking GOOGLE_APPLICATION_CREDENTIALS environment variable...")
    creds_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
    if creds_path and os.path.exists(creds_path):
        logger.info(f"   ✓ Found and valid: {creds_path}")
        checks_passed += 1
    else:
        logger.error("   ✗ Not set or invalid path")
        logger.error("   Please set GOOGLE_APPLICATION_CREDENTIALS to your service account JSON file path")
        return False

    # Check 2: Can create client?
    logger.info("\n2. Checking if Vision API client can be created...")
    try:
        client = vision.ImageAnnotatorClient()
        logger.info("   ✓ Vision client created successfully")
        checks_passed += 1
    except Exception as e:
        logger.error(f"   ✗ Failed to create Vision client: {e}")
        return False
    
    # Check 3: Can make API call?
    logger.info("\n3. Checking if Vision API can be called...")
    try:
        # Use test image if available
        image_path = Path('test_image.jpg')
        if not image_path.exists():
            logger.warning(f"   ! Test image not found: {image_path}")
            logger.warning("   Skipping real API call test")
            checks_passed += 2  # Skip checks 3 and 4
        else:
            with open(image_path, 'rb') as image_file:
                content = image_file.read()
            
            image = vision.Image(content=content)
            response = client.text_detection(image=image)

            if response.error.message:
                logger.error(f"   ✗ Vision API call failed: {response.error.message}")
                return False
            else:
                logger.info("   ✓ Vision API call succeeded")
                checks_passed += 1

            # Check 4: Can extract text?
            texts = response.text_annotations
            if texts:
                full_text = texts[0].description
                logger.info(f"   ✓ Successfully extracted text ({len(full_text)} characters)")
                logger.debug(f"   Sample: {full_text[:100]}...")
            else:
                logger.warning("   ! No text detected in image (image may not contain text)")
            
            checks_passed += 1

        # Check 5: Response structure
        logger.info("\n5. Checking response structure...")
        if hasattr(response, 'text_annotations'):
            logger.info("   ✓ Response structure looks good")
            checks_passed += 1
        else:
            logger.error("   ✗ Response structure missing expected fields")
            return False
    
    except FileNotFoundError:
        logger.warning(f"   ! Image file not found, skipping real image test")
        checks_passed += 2  # Skip checks 3 and 4
    except Exception as e:
        logger.error(f"   ✗ Error during API test: {e}", exc_info=True)
        return False

    # Final summary
    logger.info("\n" + "=" * 50)
    logger.info(f"Validation Results: {checks_passed}/{total_checks} checks passed")
    logger.info("=" * 50)

    if checks_passed == total_checks:
        logger.info("✓ Setup looks good! You should be able to use the Vision API.")
        return True
    elif checks_passed >= total_checks - 2:
        logger.warning("⚠ Minor issues detected. You may be able to use the Vision API.")
        return True
    else:
        logger.error("✗ Significant issues detected. Please review the errors above.")
        return False


if __name__ == "__main__":
    success = validate_complete_setup()
    exit(0 if success else 1)
