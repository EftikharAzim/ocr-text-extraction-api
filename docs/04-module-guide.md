# Module Guide

A file-by-file map of the codebase. Use this as a reference while reading the
source: each entry says what the module owns, its key public surface, and why
it exists as a separate unit.

## 1. Module Dependency Graph

Internal import edges (external packages omitted). Arrows point from a module to
what it imports. There are **no cycles** — `config.settings`, `request_context`,
`metrics`, and `processing` are leaves that depend on nothing internal, which is
why they can be imported from anywhere safely.

```mermaid
graph TD
    main["main.py"]
    ocr["services/ocr_service.py"]
    val["utils/validators.py"]
    url["utils/url_fetcher.py"]
    cache["utils/cache.py"]
    auth["utils/auth.py"]
    metrics["utils/metrics.py"]
    proc["utils/processing.py"]
    schemas["models/schemas.py"]
    exc["exceptions/custom_exceptions.py"]
    logger["logger.py"]
    rc["request_context.py"]
    cfg["config/settings.py"]

    main --> ocr & val & url & auth & proc & schemas & exc & metrics & logger & rc & cfg
    ocr --> cache & metrics & exc & logger & cfg
    val --> logger & cfg
    url --> exc & logger & cfg
    cache --> logger & cfg
    auth --> logger & cfg
    logger --> rc & cfg

    classDef leaf fill:#dcfce7,stroke:#16a34a,color:#111
    classDef top fill:#2563eb,stroke:#1e3a8a,color:#fff
    class cfg,rc,metrics,proc,schemas,exc leaf
    class main top
```

**Reading tip:** the green leaves have no internal dependencies — start reading
there (`config/settings.py` first) and work upward to `main.py`, which ties
everything together.

## 2. File-by-File

### Entry point

| File | Owns | Key surface |
|------|------|-------------|
| [`main.py`](../main.py) | HTTP layer: app setup, middleware, routes, error→status mapping | `app`, the four `/extract-text*` routes, `_run_ocr`, `_process_batch_item` |

`main.py` is the only module that knows about HTTP. It wires middleware (body
guard → request-ID/metrics → CORS), mounts the router at `/v1` and unversioned,
and translates exceptions into status codes. The `_run_ocr` helper is the shared
core every image endpoint funnels through — keep business logic out of the
route bodies and in here.

### Service layer

| File | Owns | Key surface |
|------|------|-------------|
| [`services/ocr_service.py`](../services/ocr_service.py) | All Vision interaction; the boundary that makes Vision swappable | `OCRService.extract_text`, `.extract_text_from_pdf`; dataclasses `OCRResult`, `PDFResult`, `PDFPageResult` |

This is the heart. It runs the blocking Vision SDK in a worker thread, bounds
concurrency with a semaphore, checks/populates the cache, classifies Vision
errors into retryable (`ServiceUnavailableError`) vs. fatal, computes
confidence, and extracts blocks/language. **If you swap OCR providers, this is
the only file that changes.**

### Validation & fetch

| File | Owns | Key surface |
|------|------|-------------|
| [`utils/validators.py`](../utils/validators.py) | Rejecting bad uploads before any paid work | `FileValidator.validate_file`, `.validate_pdf` |
| [`utils/url_fetcher.py`](../utils/url_fetcher.py) | Safely downloading user-supplied image URLs | `fetch_image`, `validate_url` |

`validators` does defense-in-depth: header size → MIME → extension → read →
Pillow magic-byte check → re-check actual size. `url_fetcher` adds the SSRF
guard (resolve host, reject private IPs, no redirects, size-capped stream).

### Support / cross-cutting

| File | Owns | Key surface |
|------|------|-------------|
| [`utils/cache.py`](../utils/cache.py) | OCR result caching, two backends | `build_cache`, `InMemoryLRUCache`, `RedisCache` |
| [`utils/auth.py`](../utils/auth.py) | Optional API-key enforcement + usage counts | `require_api_key` (FastAPI dependency), `usage_snapshot` |
| [`utils/metrics.py`](../utils/metrics.py) | In-process counters for `/metrics` | `record_request`, `record_cache_hit/miss`, `snapshot` |
| [`utils/processing.py`](../utils/processing.py) | Text cleanup + image metadata extraction | `preprocess_text`, `extract_image_metadata` |
| [`models/schemas.py`](../models/schemas.py) | The wire contract (Pydantic) | see [03-data-models.md](03-data-models.md) |
| [`exceptions/custom_exceptions.py`](../exceptions/custom_exceptions.py) | Domain exception types | `ServiceUnavailableError`, `InvalidURLError` |
| [`config/settings.py`](../config/settings.py) | All configuration, env-overridable | `settings` singleton |
| [`logger.py`](../logger.py) | Logging setup (text or JSON), request-ID injection | `logger`, `JsonFormatter`, `RequestIdFilter` |
| [`request_context.py`](../request_context.py) | Request-ID `ContextVar` shared by middleware + logger | `request_id_var` |

**Why `request_context.py` lives at the repo root, not in `utils/`:** `logger`
imports it, and `utils/__init__` used to eagerly import `validators`, which
imports `logger` — putting the contextvar under `utils/` created an import
cycle. Hoisting it to a dependency-free root module breaks the cycle. (The
`__init__.py` files are now docstring-only to prevent this class of problem
recurring.)

## 3. Configuration Surface

Everything in `config/settings.py` is overridable by environment variable or
`.env` (see [`.env.example`](../.env.example)). The settings that change
behavior the most:

```mermaid
mindmap
  root((settings))
    Scaling
      REDIS_URL
      MAX_CONCURRENT_VISION_CALLS
      CACHE_MAX_ENTRIES
      CACHE_TTL_SECONDS
    Limits
      MAX_FILE_SIZE_MB
      MAX_PDF_PAGES
      MAX_BATCH_SIZE
      MAX_REQUEST_BODY_MB
      RATE_LIMIT
      BATCH_RATE_LIMIT
    Security
      API_KEYS
      ALLOWED_ORIGINS
    OCR
      VISION_TIMEOUT_SECONDS
      LOW_CONFIDENCE_THRESHOLD
    Ops
      LOG_LEVEL
      LOG_FORMAT
      LOG_TO_FILE
```

## 4. Test Map

The suite mirrors the module structure and — crucially — runs without Google
credentials by mocking at one of two seams (see
[01-architecture.md §3](01-architecture.md#3-layering)).

| Test file | Covers | Mocks at |
|-----------|--------|----------|
| [`test_ocr_service.py`](../tests/test_ocr_service.py) | Vision interaction, cache, modes, language | Vision SDK client |
| [`test_features.py`](../tests/test_features.py) | Endpoints, query params, auth, URL guard, PDF, metrics, versioning | `OCRService` |
| [`test_batch.py`](../tests/test_batch.py) | Concurrent batch, partial failures, rate limit | `OCRService` |
| [`test_validators.py`](../tests/test_validators.py) | File validation rules | — (pure) |
| [`test_preprocess.py`](../tests/test_preprocess.py) | Text cleanup | — (pure) |
| [`test_metadata.py`](../tests/test_metadata.py) | EXIF / metadata extraction | — (pure) |
| [`test_api.py`](../tests/test_api.py) | Health, validation at HTTP level | Vision client (conftest) |
| [`test_rate_limiting.py`](../tests/test_rate_limiting.py) | Rate-limit behavior | Vision client (conftest) |

Run: `pytest tests/ -q` (92 passing, 1 skipped — the skipped one needs real
Google credentials).
