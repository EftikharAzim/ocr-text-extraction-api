import re
import unicodedata
from html import unescape
from io import BytesIO
from PIL import Image, ExifTags
import hashlib

try:
    import ftfy
except Exception:
    # Provide a minimal fallback so callers can use ftfy.fix_text() without
    # checking for None and to satisfy linters when the package isn't installed.
    class _FTFY_FALLBACK:
        @staticmethod
        def fix_text(s):
            return s

    ftfy = _FTFY_FALLBACK()


def preprocess_text(raw: str, ascii_only: bool = False) -> str:
    """
    Clean OCR text:
      - fix Unicode issues (ftfy)
      - unescape HTML entities
      - normalize Unicode (NFKC)
      - remove control chars
      - fix hyphenation across line breaks
      - collapse multiple newlines and whitespace
    """
    if raw is None:
        return ""

    text = raw

    if ftfy:
        try:
            text = ftfy.fix_text(text)
        except Exception:
            # ftfy is best-effort
            pass

    text = unescape(text)
    text = unicodedata.normalize("NFKC", text)

    # Remove control characters except tab/newline/carriage return
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]+", " ", text)

    # Fix hyphenation across line breaks: 'exam-\nple' -> 'example'
    text = re.sub(r"-\s*\n\s*", "", text)

    # Normalize line endings
    text = text.replace("\r", "\n")

    # Replace multiple newlines with a single newline; then replace single newlines by space
    text = re.sub(r"\n+", " ", text)

    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()

    if ascii_only:
        # Use unidecode if available; otherwise fall back to noop
        try:
            # import at runtime to keep dependency optional
            from unidecode import unidecode

        except Exception:
            def unidecode(s):
                return s

        try:
            text = unidecode(text)
        except Exception:
            pass

    return text


def _get_exif_dict(pil_image):
    exif = {}
    try:
        raw_exif = pil_image._getexif() or {}
        for tag_id, value in raw_exif.items():
            name = ExifTags.TAGS.get(tag_id, tag_id)
            exif[name] = value
    except Exception:
        pass
    return exif


def _rational_to_float(r):
    try:
        if isinstance(r, tuple) and len(r) == 2:
            return float(r[0]) / float(r[1])
        return float(r)
    except Exception:
        return None


def _convert_gps(gps_info):
    if not gps_info:
        return None

    try:
        lat = gps_info.get("GPSLatitude")
        lat_ref = gps_info.get("GPSLatitudeRef", "N")
        lon = gps_info.get("GPSLongitude")
        lon_ref = gps_info.get("GPSLongitudeRef", "E")
        if lat and lon:
            lat_deg = _rational_to_float(lat[0])
            lat_min = _rational_to_float(lat[1])
            lat_sec = _rational_to_float(lat[2])
            lon_deg = _rational_to_float(lon[0])
            lon_min = _rational_to_float(lon[1])
            lon_sec = _rational_to_float(lon[2])
            lat_dd = (lat_deg or 0) + (lat_min or 0) / 60 + (lat_sec or 0) / 3600
            lon_dd = (lon_deg or 0) + (lon_min or 0) / 60 + (lon_sec or 0) / 3600
            if lat_ref and lat_ref.upper() == "S":
                lat_dd = -lat_dd
            if lon_ref and lon_ref.upper() == "W":
                lon_dd = -lon_dd
            return {"latitude": round(lat_dd, 7), "longitude": round(lon_dd, 7)}
    except Exception:
        return None

    return None


def extract_image_metadata(image_bytes: bytes, filename: str = None) -> dict:
    """
    Return metadata dict for an image (Pillow based).
    """
    result = {}
    result["file_size"] = len(image_bytes)
    result["sha256"] = hashlib.sha256(image_bytes).hexdigest()
    if filename:
        result["filename"] = filename

    try:
        with Image.open(BytesIO(image_bytes)) as img:
            result["format"] = img.format
            result["mode"] = img.mode
            result["width"], result["height"] = img.size
            dpi = img.info.get("dpi")
            if dpi:
                result["dpi"] = dpi
            result["info_keys"] = list(img.info.keys())
            exif = _get_exif_dict(img)
            if exif:
                result["exif"] = exif
                # Try to extract GPS info if present
                gps_raw = exif.get("GPSInfo")
                # `gps_raw` may be a dict of tag ids -> values; convert tag ids to names if needed
                if isinstance(gps_raw, dict):
                    # Map numeric keys to names
                    gps_named = {}
                    for k, v in gps_raw.items():
                        name = ExifTags.GPSTAGS.get(k, k)
                        gps_named[name] = v
                    result["gps"] = _convert_gps(gps_named)
                else:
                    result["gps"] = None
    except Exception as e:
        result["error"] = f"failed_to_read_image: {str(e)}"

    return result
