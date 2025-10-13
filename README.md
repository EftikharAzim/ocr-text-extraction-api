# OCR Image Text Extraction API

A serverless REST API built with FastAPI and deployed on Google Cloud Run that extracts text from images using Google Cloud Vision API.

## 🚀 Live Demo

**API Endpoint:** 
```bash
https://ocr-api-617924389427.us-central1.run.app/
```

**Interactive Documentation:** 
```bash
https://ocr-api-617924389427.us-central1.run.app/docs
```

**Quick Test**

```bash
curl -X POST -F "image=@test_image.jpg" https://ocr-api-617924389427.us-central1.run.app/extract-text
```

---

## 📋 Features

- **OCR Text Extraction** from JPG/JPEG/PNG/GIF images using Google Cloud Vision API
- **Batch Processing** support for multiple images in a single request
- **File Validation** with size limits (10MB) and format checking
- **Rate Limiting** (10 requests per minute per IP)
- **Performance Metrics** including confidence scores and processing time
- **Error Handling** for invalid files, unsupported formats, and edge cases
- **Production-Ready** deployment on Google Cloud Run with auto-scaling

---

## 🛠️ Technology Stack

- **Framework:** FastAPI (Python 3.11)
- **OCR Engine:** Google Cloud Vision API
- **Deployment:** Google Cloud Run
- **Containerization:** Docker

---

## 🏛️ Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          Client Applications                             │
│                    (Web Browser, Mobile App, CLI)                        │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │
                                │ HTTP/HTTPS Requests
                                │ (POST /extract-text, /extract-text/batch)
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                        Google Cloud Run                                  │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │                     FastAPI Application                           │  │
│  │                                                                   │  │
│  │  ┌─────────────┐  ┌──────────────┐  ┌────────────────────────┐  │  │
│  │  │   Routes    │  │ Rate Limiter │  │   Error Handling       │  │  │
│  │  │  (main.py)  │  │  (slowapi)   │  │  (Custom Exceptions)   │  │  │
│  │  └──────┬──────┘  └──────┬───────┘  └───────────┬────────────┘  │  │
│  │         │                 │                      │               │  │
│  │         └─────────────────┼──────────────────────┘               │  │
│  │                           ▼                                      │  │
│  │  ┌────────────────────────────────────────────────────────────┐  │  │
│  │  │              File Validator (utils/)                       │  │  │
│  │  │  • Size Check (max 10MB)                                   │  │  │
│  │  │  • Format Check (JPG/PNG/GIF)                              │  │  │
│  │  │  • Content-Type Validation                                 │  │  │
│  │  └─────────────────────────┬──────────────────────────────────┘  │  │
│  │                            │                                     │  │
│  │                            ▼                                     │  │
│  │  ┌────────────────────────────────────────────────────────────┐  │  │
│  │  │              OCR Service (services/)                       │  │  │
│  │  │  • Image Processing                                        │  │  │
│  │  │  • Caching (SHA256-based)                                  │  │  │
│  │  │  • Confidence Calculation                                  │  │  │
│  │  └─────────────────────────┬──────────────────────────────────┘  │  │
│  │                            │                                     │  │
│  │                            │ API Call                            │  │
│  └────────────────────────────┼─────────────────────────────────────┘  │
└─────────────────────────────────┼─────────────────────────────────────┘
                                  │
                                  ▼
                    ┌──────────────────────────────┐
                    │  Google Cloud Vision API     │
                    │  • Text Detection            │
                    │  • OCR Processing            │
                    │  • Confidence Scoring        │
                    └──────────────┬───────────────┘
                                  │
                                  │ JSON Response
                                  ▼
                    ┌──────────────────────────────┐
                    │   Text Processing (utils/)   │
                    │  • Text Cleanup (ftfy)       │
                    │  • Unicode Normalization     │
                    │  • Metadata Extraction       │
                    └──────────────┬───────────────┘
                                  │
                                  │ Processed Result
                                  ▼
                    ┌──────────────────────────────┐
                    │   Response Models (models/)  │
                    │  • OCRResponse               │
                    │  • BatchOCRResponse          │
                    │  • ErrorResponse             │
                    └──────────────┬───────────────┘
                                  │
                                  │ JSON Response
                                  ▼
                    ┌──────────────────────────────┐
                    │      Client Application      │
                    │  {                           │
                    │    "success": true,          │
                    │    "text": "...",            │
                    │    "confidence": 0.95        │
                    │  }                           │
                    └──────────────────────────────┘

Data Flow:
─────────
1. Client → FastAPI (Image Upload)
2. FastAPI → File Validator (Size/Format Check)
3. FastAPI → OCR Service (Process Image)
4. OCR Service → Google Vision API (Extract Text)
5. Vision API → Text Processing (Clean & Format)
6. Text Processing → Response Models (Structure Data)
7. Response Models → Client (JSON Response)

Key Components:
───────────────
• Rate Limiting: 10 requests/minute per IP (slowapi)
• File Validation: Max 10MB, JPG/PNG/GIF only
• Caching: In-memory SHA256-based cache
• Error Handling: Custom exceptions with detailed messages
• Logging: Structured logging with request tracking
```

---

## 📡 API Documentation

### Health Check Endpoint

**Endpoint:** `GET /`

**Response (200):**
```json
{
  "status": "healthy",
  "service": "OCR Text Extraction API",
  "version": "1.0.0"
}
```

### Extract Text Endpoint

**Endpoint:** `POST /extract-text`

**Request:**
- Method: `POST`
- Content-Type: `multipart/form-data`
- Body: Form field `image` with JPG/JPEG/PNG/GIF file (max 10MB)

**Success Response (200):**
```json
{
  "success": true,
  "text": "Extracted text content here",
  "confidence": 0.95,
  "processing_time_ms": 1234
}
```

**Error Response (400/413/415/429/500/503):**
```json
{
  "success": false,
  "error": "Error message description",
  "processing_time_ms": 123
}
```

### Batch Extract Text Endpoint

**Endpoint:** `POST /extract-text/batch`

**Request:**
- Method: `POST`
- Content-Type: `multipart/form-data`
- Body: Multiple form fields `images` with image files (max 10MB each)

**Success Response (200):**
```json
{
  "success": true,
  "results": [
    {
      "filename": "image1.jpg",
      "text": "Extracted text",
      "confidence": 0.95,
      "processing_time_ms": 1234
    }
  ],
  "total_images": 1,
  "successful": 1,
  "failed": 0
}
```

### HTTP Status Codes

| Code | Description |
|------|-------------|
| 200  | Success - Text extracted |
| 400  | Bad Request - No file uploaded or invalid request |
| 413  | Payload Too Large - File exceeds 10MB |
| 415  | Unsupported Media Type - Invalid file format |
| 429  | Too Many Requests - Rate limit exceeded (10/min) |
| 500  | Internal Server Error - OCR processing failed |
| 503  | Service Unavailable - Google Vision API unavailable |

### Example Usage

```bash
# Basic request
curl -X POST -F "image=@sample.jpg" https://ocr-api-617924389427.us-central1.run.app/extract-text

# Batch processing multiple images
curl -X POST -F "images=@image1.jpg" -F "images=@image2.png" https://ocr-api-617924389427.us-central1.run.app/extract-text/batch

# With verbose output
curl -v -X POST -F "image=@invoice.jpg" https://ocr-api-617924389427.us-central1.run.app/extract-text

# Save response to file
curl -X POST -F "image=@document.jpg" https://ocr-api-617924389427.us-central1.run.app/extract-text -o response.json
```

---

## 🏗️ Architecture & Implementation

### OCR Service Choice

**Google Cloud Vision API** was chosen for:
- **High Accuracy:** Production-grade text detection with 95%+ confidence
- **Native GCP Integration:** Seamless authentication and deployment on Cloud Run
- **Multi-Language Support:** Handles various text orientations and languages
- **Free Tier:** 1,000 API calls/month included

### File Upload Handling

1. **Validation:** File type check (JPG/JPEG/PNG/GIF) and size limit (10MB)
2. **In-Memory Processing:** No disk storage - file streamed directly to Vision API
3. **Security:** Content-type verification and size enforcement
4. **Rate Limiting:** IP-based throttling (10 requests/minute)

### Deployment Strategy

- **Containerized:** Docker image with Python 3.11 slim base
- **Serverless:** Google Cloud Run with auto-scaling (0 to N instances)
- **CI/CD Ready:** Single command deployment via `gcloud`
- **Environment Variables:** Secure credential management via GCP

---

## 🚦 Local Setup

### Prerequisites

- Python 3.11+
- Google Cloud Project with Vision API enabled
- Service Account JSON key file

### Installation

1. **Clone the repository**
```bash
git clone https://github.com/EftikharAzim/ocr-text-extraction-api.git
cd ocr-text-extraction-api
```

2. **Create virtual environment**
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Set up Google Cloud credentials**
```bash
export GOOGLE_APPLICATION_CREDENTIALS="path/to/service-account-key.json"
```

5. **Run locally**
```bash
uvicorn main:app --host 0.0.0.0 --port 8080
```

Access the API at `http://localhost:8080`  
Interactive docs at `http://localhost:8080/docs`

---

## ☁️ Cloud Deployment

### Deploy to Google Cloud Run

1. **Authenticate with GCP**
```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
```

2. **Build and deploy**
```bash
gcloud run deploy ocr-api \
  --source . \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated
```

3. **Get service URL**
```bash
gcloud run services describe ocr-api --region us-central1 --format="value(status.url)"
```

### Environment Setup for Cloud Run

Credentials are automatically managed via Cloud Run's default service account with Vision API permissions.

---

## 🧪 Testing

### Sample Images

The `test_images/` directory contains test images:
- `jpg_text.jpg` - JPG image with text
- `png_text.png` - PNG image with text
- `gif_text.gif` - GIF image with text
- `jpg_no_text.jpg` - JPG without text
- `png_no_text.png` - PNG without text

### Run Tests

```bash
# Run full test suite
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=. --cov-report=html

# Test specific module
pytest tests/test_api.py -v

# Test with sample image
curl -X POST -F "image=@test_images/jpg_text.jpg" http://localhost:8080/extract-text

# Test batch processing
curl -X POST -F "images=@test_images/jpg_text.jpg" -F "images=@test_images/png_text.png" http://localhost:8080/extract-text/batch
```

---

## 📂 Project Structure

```
ocr-api/
├── main.py                 # FastAPI application and routes
├── requirements.txt        # Python dependencies
├── Dockerfile              # Container configuration
├── logger.py               # Logging configuration
├── config/                 # Configuration management
│   └── settings.py         # Centralized settings
├── models/                 # Pydantic schemas
│   └── schemas.py          # Request/response models
├── services/               # Business logic
│   └── ocr_service.py      # OCR processing service
├── utils/                  # Utility functions
│   ├── validators.py       # File validation
│   └── processing.py       # Text/image processing
├── exceptions/             # Custom exceptions
│   └── custom_exceptions.py
├── tests/                  # Comprehensive test suite
│   ├── conftest.py         # Test fixtures
│   ├── test_api.py         # API endpoint tests
│   ├── test_batch.py       # Batch processing tests
│   ├── test_file_validation.py
│   ├── test_ocr_service.py
│   └── ...
├── test_images/            # Test image files
├── scripts/                # Utility scripts
├── .gitignore              # Git ignore patterns
├── .flake8                 # Linter configuration
├── pyproject.toml          # Python tool configuration
└── README.md               # This file
```

---

## 🔒 Security Considerations

- **File Size Limit:** 10MB maximum to prevent DOS attacks
- **Format Validation:** JPG/JPEG/PNG/GIF accepted via MIME type check
- **No Persistence:** Files processed in-memory, never stored on disk
- **Rate Limiting:** IP-based (10 requests/minute) using slowapi
- **IAM Security:** Service account with minimal permissions (Vision API only)
- **Content Validation:** File extension and content-type verification

---

## 📊 Performance Metrics

Typical processing times on Cloud Run (1GB memory, 1 CPU):
- Simple text image (< 1MB): ~800-1200ms
- Complex document (5MB): ~1500-2500ms
- Cold start penalty: +2000ms (first request after idle)

---

## 🎯 Future Enhancements
- [ ] Redis caching for identical images
- [ ] Advanced text preprocessing and cleanup
- [ ] Language detection and translation
- [ ] PDF document support
- [ ] Async processing with webhooks
- [ ] TIFF format support

---

## 🙏 Acknowledgments

- Google Cloud Vision API for OCR capabilities
- FastAPI for the excellent web framework
- Google Cloud Run for serverless deployment