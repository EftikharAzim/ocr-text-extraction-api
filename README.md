# OCR Image Text Extraction API

A serverless REST API built with FastAPI and deployed on Google Cloud Run that extracts text from images and PDFs using Google Cloud Vision API.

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

> Note: the live Cloud Run demo scales to zero when idle (first request may take ~10–15s to cold-start) and currently runs v1.0.0 (core image OCR). Newer PDF, URL, and `/v1/analyze` LLM extraction features are on `main` and run locally via Docker or `uvicorn`.

---

## 📋 Features

- **OCR Text Extraction** from JPG/JPEG/PNG/GIF images using Google Cloud Vision API
- **PDF Support** — extract per-page text from PDFs (first 5 pages, Vision sync limit)
- **Extract from URL** — fetch and OCR a public image URL (with SSRF protection)
- **Batch Processing** — up to 5 images per request, processed **concurrently**
- **Detection Modes** — `document` (dense text) or `sparse` (signs, photos)
- **Language Hints + Detection** — pass hints (`languages=en,bn`), get the detected language back
- **Structured Output** — `detail=blocks` returns per-block text, confidence, and bounding boxes
- **Text Cleanup** — optional Unicode fixing, de-hyphenation, whitespace normalization (`clean=true`)
- **Image Metadata** — optional format/dimensions/EXIF info (`include_metadata=true`; GPS stripped by default for privacy)
- **File Validation** — size limits (10MB), format checking, magic-byte verification
- **Rate Limiting** — per-IP on every extraction endpoint (single and batch)
- **API Key Auth (optional)** — set `API_KEYS` to require an `X-API-Key` header
- **Observability** — request-ID correlation in logs, structured JSON logging (`LOG_FORMAT=json`), `/metrics` endpoint with latency and cache stats
- **Non-blocking** — Vision calls run off the event loop; the server stays responsive under load
- **Backpressure** — concurrent Vision calls are bounded per instance; bursts queue instead of stampeding the quota
- **Redis-ready** — set `REDIS_URL` and both rate limiting and the OCR cache become shared across instances
- **Versioned API** — `/v1/...` is canonical; unversioned paths remain as compatible aliases
- **Request body guard** — oversized requests rejected by Content-Length before the body is parsed
- **CI/CD** — GitHub Actions: lint + tests on every push, optional auto-deploy to Cloud Run
- **Structured Extraction (LLM, optional)** — `/v1/analyze` turns a document into schema-validated JSON (invoice/receipt presets) via a pluggable provider (OpenAI/Groq/Anthropic or **free local Ollama**), with a provider-agnostic eval harness

---

## 📐 Design Documentation

Full design docs with architecture, flow, sequence, and data-model diagrams
live in [`docs/`](docs/). Start with the [docs index](docs/README.md), or jump to:

- [Architecture & design decisions](docs/01-architecture.md) — components, layering, deployment, and the "why" behind each choice
- [Request flow](docs/02-request-flow.md) — flowchart + sequence diagrams per endpoint
- [Data models](docs/03-data-models.md) — request/response shapes and error-code catalogue
- [Module guide](docs/04-module-guide.md) — file-by-file map and dependency graph

---

## 🛠️ Technology Stack

- **Framework:** FastAPI (Python 3.11)
- **OCR Engine:** Google Cloud Vision API
- **Deployment:** Google Cloud Run
- **Containerization:** Docker

---

## 📡 API Documentation

**Versioning:** all extraction endpoints are served at `/v1/...` (canonical,
shown in `/docs`) and at the unversioned paths below (kept as stable aliases
for existing clients). New integrations should use `/v1`.

### `GET /` — Health Check

```json
{
  "status": "healthy",
  "service": "OCR Text Extraction API",
  "version": "1.1.0"
}
```

### `GET /metrics` — Metrics

Per-instance request counts, average latency, cache hit/miss stats, and (truncated) per-API-key usage. Resets on restart.

### `POST /extract-text` — Extract Text from an Image

- Content-Type: `multipart/form-data`, form field `image` (JPG/JPEG/PNG/GIF, max 10MB)
- Rate limited per IP (default 10/minute)

**Query parameters** (all optional):

| Param | Default | Description |
|-------|---------|-------------|
| `clean` | `false` | Clean the text: fix Unicode, de-hyphenate line breaks, collapse whitespace |
| `ascii_only` | `false` | With `clean=true`, transliterate output to ASCII |
| `detail` | `text` | `blocks` adds per-block text, confidence, and bounding boxes |
| `languages` | — | Comma-separated language hints, e.g. `en,bn` |
| `mode` | `document` | `document` for dense text, `sparse` for signs/photos |
| `include_metadata` | `false` | Include image format, dimensions, and EXIF in the response |
| `include_gps` | `false` | With metadata, include GPS EXIF (off by default for privacy) |

**Success Response (200):**
```json
{
  "success": true,
  "text": "Extracted text content here",
  "confidence": 0.95,
  "processing_time_ms": 1234,
  "message": "Text extracted successfully.",
  "detected_language": "en"
}
```

With `detail=blocks`, each block looks like:
```json
{
  "text": "INVOICE #1234",
  "confidence": 0.97,
  "bounding_box": {"x_min": 32, "y_min": 18, "x_max": 410, "y_max": 64}
}
```

**Error Response (400/413/429/500/503):**
```json
{
  "detail": {
    "success": false,
    "error_message": "File size 12582912 bytes exceeds 10MB limit.",
    "error_code": "FILE_TOO_LARGE"
  }
}
```

### `POST /extract-text/batch` — Batch Extraction

- Form field `images`, up to 5 files, processed concurrently
- Same query parameters as `/extract-text`
- Rate limited separately (default 5/minute)
- Per-image failures are reported in place; the request still returns 200

**Success Response (200):**
```json
{
  "success": true,
  "results": [
    {
      "success": true,
      "text": "Extracted text",
      "confidence": 0.95,
      "processing_time_ms": 1234,
      "message": "Text extracted successfully.",
      "filename": "image1.jpg"
    },
    {
      "success": false,
      "error_message": "Invalid content type: text/plain. ...",
      "error_code": "INVALID_CONTENT_TYPE",
      "filename": "notes.txt"
    }
  ],
  "total_images": 2,
  "successful": 1,
  "failed": 1,
  "total_processing_time_ms": 1234
}
```

### `POST /extract-text/url` — Extract from an Image URL

- JSON body: `{"url": "https://example.com/image.jpg"}`
- Same query parameters as `/extract-text`
- Only public `http(s)` URLs: private/internal addresses (localhost, 10.x, 169.254.x, …) are rejected and redirects are not followed (SSRF protection)

### `POST /extract-text/pdf` — Extract from a PDF

- Form field `pdf` (`application/pdf`, max 10MB)
- Processes the **first 5 pages** (Vision synchronous limit)
- Supports `clean` / `ascii_only` query parameters

**Success Response (200):**
```json
{
  "success": true,
  "text": "Page one text\nPage two text",
  "pages": [
    {"page": 1, "text": "Page one text", "confidence": 0.93},
    {"page": 2, "text": "Page two text", "confidence": 0.88}
  ],
  "total_pages_processed": 2,
  "total_pages": 2,
  "complete": true,
  "processing_time_ms": 2400,
  "message": "Text extracted successfully."
}
```

### Local invoice review

Open `/invoice-review/` on the running FastAPI server. Upload a PDF or photo, check
the five editable fields against the preview, then confirm and download the CSV.
You can choose multiple files to create a review queue. Select and extract each
invoice in turn. The batch export includes only the invoices you have confirmed.
Matching vendor and invoice numbers flag both invoices as possible duplicates.
Exporting matching rows asks for confirmation.
The queue and edits live in the current tab.
Use **Show source** to see a matching OCR snippet and open the matching PDF page
when available. When a value has no identifiable match, check the original
manually. A matching snippet can help you find a value and still needs review.
For uploads, enable `ANALYZE_ENABLED` and configure Vision and an LLM provider.
Enter an API key in the review screen if the server requires one.

Use **Try sample invoice** to review a fictional invoice without calling either
provider. To run just the sample screen without starting FastAPI, serve the
static files locally and open `http://127.0.0.1:8090/`.

```bash
python -m http.server 8090 --bind 127.0.0.1 --directory web/invoice-review
```

The provisional CSV has one row per invoice and five columns in this order:
`vendor_name`, `invoice_number`, `invoice_date`, `currency`, `total`.
The browser creates the CSV from the values you confirm. Use synthetic files for
this prototype until customer upload access and retention are in place.

#### Other documents

Open **Other documents** in the workspace for general text extraction, receipt
review, and bank statement review. General extraction uses Vision and supports
copying or downloading plain text. The raw PDF endpoint returns available page
text and flags incomplete results. Receipt and statement extraction also need
the configured model. Review receipt fields or check, add, and remove statement
rows before confirming CSV export.

#### Private pilot configuration

Set `PRIVATE_PILOT=true`, `ANALYZE_ENABLED=true` and at least one high-entropy
`API_KEYS` value through the staging environment or its secret manager. Use an
authenticated staging service over HTTPS. On Cloud Run, use an attached service
account with permission to call Vision and configure a reachable LLM endpoint.
The existing public demo and its CI deployment are separate from pilot staging.

Private mode requires the key before upload processing, restricts metrics,
disables URL intake and bypasses both document caches. It marks upload responses
as `no-store`. The app processes originals and OCR output for the request.
The browser keeps the review in the current tab. Downloaded CSVs are stored by
the operator. Check Vision and LLM retention settings for your specific provider
accounts before using real customer documents.

### `POST /v1/analyze` — Structured Document Extraction (LLM)

OCR a document image or PDF, then use a configurable LLM to return **schema-validated
JSON** (e.g. an invoice's vendor, totals, and line items). Disabled by default —
set `ANALYZE_ENABLED=true` and configure a provider (see below).

- Upload one file with form field `image` or `pdf`. Set query parameter
  `schema` to `invoice`, `receipt`, or `bank_statement`.
- PDF results report `total_pages` and `total_pages_processed`. The API returns
  `422 PDF_INCOMPLETE` when it cannot confirm all pages were processed within the
  five-page limit.
- Image analysis supports `languages=en,bn` and `use_blocks=true`.
- For invoices, `missing_fields` lists blank or missing review fields. Check all
  extracted values against the source document before recording the invoice.
- Invoice monetary values are decimal strings in JSON to preserve precision.
- `field_evidence` contains matching OCR snippets for identifiable invoice fields.
  Each PDF match includes a 1-based `page`. Missing or ambiguous matches are omitted.
- Bank statement analysis returns ordered `transactions` with date, description,
  debit, credit, and balance. Amounts use decimal strings. Check every row
  against the statement before exporting or importing it into accounting software.

```bash
curl -X POST -F "image=@invoice.jpg" \
  "http://localhost:8080/v1/analyze?schema=invoice"

curl -X POST -F "pdf=@invoice.pdf" \
  "http://localhost:8080/v1/analyze?schema=invoice"
```

**Success Response (200):**
```json
{
  "success": true,
  "schema_name": "invoice",
  "data": {
    "vendor_name": "ACME SUPPLIES LTD",
    "invoice_number": "INV-2024-042",
    "total": "110.00",
    "line_items": [{"description": "Widget A", "quantity": 10, "amount": "50.00"}]
  },
  "provider": "openai_compatible",
  "model": "llama3.1",
  "ocr_confidence": 0.96,
  "processing_time_ms": 1840,
  "cache_hit": false,
  "missing_fields": ["invoice_date", "currency"],
  "message": "Review needed: fill in missing invoice fields."
}
```

#### Choosing a provider (incl. free options)

The LLM provider is pluggable via env. **This does not use a Claude/ChatGPT
subscription** — those are chat apps; calling a model from your backend uses the
provider's pay-as-you-go **API**, billed separately. Free paths exist:

| `LLM_PROVIDER` / `LLM_BASE_URL` | Provider | Cost |
|---|---|---|
| `openai_compatible` + `http://localhost:11434/v1` | **Ollama (local)** | **Free** — runs on your machine, no key |
| `openai_compatible` + `https://api.groq.com/openai/v1` | Groq | Free tier (rate-limited) |
| `openai_compatible` + `https://api.openai.com/v1` | OpenAI | Paid (API credits) |
| `anthropic` (needs `pip install anthropic`) | Anthropic | Paid (API credits) |

Default is local Ollama, so you can run the whole feature — including the eval
harness — for **$0**. See [`evals/README.md`](evals/README.md) for the
provider-agnostic accuracy harness (field accuracy, precision/recall, and
hallucination rate).

### Authentication (optional)

Set `API_KEYS=key1,key2` in the environment to require an `X-API-Key` header on all extraction endpoints. When unset (default), the API is open. Per-key usage counts appear in `/metrics`.

```bash
curl -X POST -H "X-API-Key: key1" -F "image=@sample.jpg" .../extract-text
```

### HTTP Status Codes

| Code | Description |
|------|-------------|
| 200  | Success — text extracted (batch: even with per-image failures) |
| 400  | Bad Request — invalid file, format, URL, or batch size |
| 401  | Unauthorized — missing/invalid API key (when auth is enabled) |
| 413  | Payload Too Large — file exceeds 10MB |
| 422  | Validation Error — missing required field or invalid query param |
| 429  | Too Many Requests — rate limit exceeded |
| 500  | Internal Server Error — OCR processing failed |
| 502  | Bad Gateway — LLM returned unusable output (`/analyze`) |
| 503  | Service Unavailable — Vision API down, or analysis disabled / LLM provider unavailable |

### Example Usage

```bash
# Basic request
curl -X POST -F "image=@sample.jpg" http://localhost:8080/extract-text

# Cleaned text with language hints, sparse mode (e.g. a street sign)
curl -X POST -F "image=@sign.jpg" "http://localhost:8080/extract-text?clean=true&languages=en,bn&mode=sparse"

# Structured blocks with bounding boxes
curl -X POST -F "image=@invoice.jpg" "http://localhost:8080/extract-text?detail=blocks"

# Batch processing multiple images
curl -X POST -F "images=@image1.jpg" -F "images=@image2.png" http://localhost:8080/extract-text/batch

# From a URL
curl -X POST -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/image.jpg"}' http://localhost:8080/extract-text/url

# PDF
curl -X POST -F "pdf=@document.pdf" http://localhost:8080/extract-text/pdf

# Metrics
curl http://localhost:8080/metrics
```

---

## 🏗️ Architecture & Implementation

### Request Flow

```
Client ──▶ FastAPI (request-ID middleware, rate limiter, optional API-key auth)
              │
              ▼
        File Validator ── size / content-type / extension / magic bytes (Pillow, %PDF)
              │
              ▼
        OCR Service ──▶ Google Cloud Vision API  (async via worker thread,
              │          30s timeout, bounded LRU cache, language hints,
              │          document/sparse mode, PDF file annotation)
              ▼
        Optional post-processing ── text cleanup (ftfy/Unicode), metadata (EXIF, GPS-stripped)
              │
              ▼
        Pydantic response models ──▶ JSON (X-Request-ID header, /metrics counters)
```

### Design Decisions

- **Non-blocking Vision calls.** The Vision client is synchronous; calls run via
  `asyncio.to_thread` so the event loop keeps serving requests (health checks,
  other extractions) while OCR is in flight. Batch images run concurrently with
  `asyncio.gather`, and a per-instance semaphore (`MAX_CONCURRENT_VISION_CALLS`)
  bounds in-flight Vision calls so bursts queue instead of blowing the quota.
- **Two-mode state.** With `REDIS_URL` unset, the OCR cache is a bounded
  in-memory LRU and rate limits are per instance — correct for one instance.
  With `REDIS_URL` set (e.g. Memorystore), both the cache (with TTL) and the
  rate-limit counters are shared across all instances. Redis failures fail
  open: a cache outage degrades to "no cache", it never takes OCR down.
- **Real client IPs.** uvicorn runs with `--proxy-headers` so rate limiting
  keys on the actual client IP from `X-Forwarded-For`, not the load balancer.
- **Privacy default.** Image EXIF can embed GPS coordinates. Metadata responses
  strip GPS unless the caller explicitly passes `include_gps=true`.
- **SSRF guard.** URL extraction resolves the hostname and rejects any
  private/loopback/link-local/reserved address before connecting, and refuses
  redirects (a redirect could bounce to an internal address after the check).
- **Logging.** Stdout-only by default (Cloud Run's filesystem is in-memory, so
  log files would eat instance RAM); every line carries the request ID set by
  middleware. Set `LOG_TO_FILE=true` for local file logging.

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

Configuration lives in `config/settings.py`; every setting can be overridden
via environment variables or `.env` (see `.env.example`).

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

Credentials are automatically managed via Cloud Run's default service account
with Vision API permissions. To require API keys, set
`--set-env-vars API_KEYS=your-key-1,your-key-2`.

### CI/CD

`.github/workflows/ci.yml` runs flake8 + the full test suite on every push and
PR. The deploy job is gated: set repository secrets
`GCP_WORKLOAD_IDENTITY_PROVIDER` and `GCP_SERVICE_ACCOUNT`, plus repository
variable `GCP_DEPLOY=true`, and pushes to `main` deploy to Cloud Run
automatically (with a post-deploy smoke test).

---

## 📈 Scaling Beyond a Demo

Honest sizing: at large scale the bottlenecks are **Vision API quota and
cost**, not this app. 1M requests/month ≈ $1,500/month in Vision charges
(`$1.50/1k` after the free tier) — at that point OCR cost dominates every
infrastructure decision. What the codebase and config already support:

| Concern | Mechanism |
|---------|-----------|
| Multi-instance rate limits | `REDIS_URL` → shared slowapi counters (Memorystore) |
| Multi-instance cache | `REDIS_URL` → shared OCR cache with TTL |
| Quota stampedes | `MAX_CONCURRENT_VISION_CALLS` semaphore per instance |
| Event-loop stalls | Vision calls in worker threads, concurrent batch |
| Memory abuse | `MAX_REQUEST_BODY_MB` guard + per-file limits |
| Log volume | `LOG_FORMAT=json` → indexed, filterable Cloud Logging |
| Client breakage | `/v1` versioned API surface |

Recommended Cloud Run flags for real traffic:

```bash
gcloud run deploy ocr-api --source . --region us-central1 \
  --min-instances 1 \          # kill cold starts
  --concurrency 40 \           # ~5x MAX_CONCURRENT_VISION_CALLS
  --memory 1Gi --cpu 1 \
  --set-env-vars LOG_FORMAT=json,REDIS_URL=redis://MEMORYSTORE_IP:6379,API_KEYS=...
```

What is deliberately **not** built, and what to reach for at the next order of
magnitude:

- **Per-key quotas/billing tiers** — needs a real key store (Firestore/Cloud
  SQL) instead of env-var keys; or put API Gateway / Apigee in front and let it
  own auth + quotas.
- **Large PDFs (>5 pages)** — needs the async Vision API via GCS
  (`async_batch_annotate_files`) plus a job queue (Cloud Tasks) and a webhook
  or polling endpoint.
- **Alerting/SLOs** — `/metrics` is per-instance JSON; production monitoring
  belongs in Cloud Monitoring with log-based metrics and alert policies.
- **DDoS / billing protection at the edge** — Cloud Armor in front of the
  load balancer; application rate limiting is the second line, not the first.

---

## 🧪 Testing

The suite runs **without Google credentials** — the Vision client is mocked.

```bash
# Run full test suite
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=. --cov-report=html

# Test specific module
pytest tests/test_features.py -v

# Manual test with a sample image
curl -X POST -F "image=@test_images/jpg_text.jpg" http://localhost:8080/extract-text
```

The `test_images/` directory contains sample images with and without text in
JPG/PNG/GIF formats.

---

## 📂 Project Structure

```
ocr-api/
├── main.py                 # FastAPI application, routes, middleware
├── request_context.py      # Request-ID contextvar (log correlation)
├── logger.py               # Logging configuration
├── requirements.txt        # Python dependencies
├── Dockerfile              # Container configuration
├── config/
│   └── settings.py         # Centralized settings (env-overridable)
├── models/
│   └── schemas.py          # Request/response models
├── services/
│   └── ocr_service.py      # Vision API integration (async, cached, PDF)
├── utils/
│   ├── validators.py       # Image and PDF validation
│   ├── processing.py       # Text cleanup + image metadata extraction
│   ├── url_fetcher.py      # SSRF-guarded URL download
│   ├── auth.py             # Optional API-key auth + usage tracking
│   ├── cache.py            # OCR cache: in-memory LRU or Redis
│   └── metrics.py          # In-process metrics for /metrics
├── .github/workflows/
│   └── ci.yml              # Lint + test on push; gated Cloud Run deploy
├── exceptions/
│   └── custom_exceptions.py
├── tests/                  # Test suite (runs without GCP credentials)
├── test_images/            # Sample images
└── README.md
```

---

## 🔒 Security Considerations

- **File Size Limit:** 10MB maximum, checked against headers *and* actual bytes
- **Format Validation:** MIME type, extension, and magic-byte checks (Pillow for images, `%PDF` header for PDFs)
- **SSRF Protection:** URL extraction rejects private/internal addresses and redirects
- **Privacy:** GPS EXIF stripped from metadata responses by default
- **No Persistence:** files processed in-memory, never stored on disk
- **Rate Limiting:** per-IP on all extraction endpoints (per-instance)
- **Optional API Keys:** `X-API-Key` enforcement with per-key usage tracking
- **IAM Security:** service account with minimal permissions (Vision API only)

---

## 📊 Performance Metrics

Typical processing times on Cloud Run (1GB memory, 1 CPU):
- Simple text image (< 1MB): ~800–1200ms
- Complex document (5MB): ~1500–2500ms
- Cache hit (repeated image): < 5ms
- Cold start penalty: +2000ms (first request after idle)

Live counters: `GET /metrics`.

---

## 🎯 Future Enhancements
- [ ] Redis-backed cache and rate limiting (needed for multi-instance)
- [ ] Async job API with webhooks for large PDFs (> 5 pages, via GCS + `async_batch_annotate_files`)
- [ ] Translation of extracted text
- [ ] TIFF format support
- [ ] Searchable-PDF output (overlay recognized text on the original)

---

## 🙏 Acknowledgments

- Google Cloud Vision API for OCR capabilities
- FastAPI for the excellent web framework
- Google Cloud Run for serverless deployment
