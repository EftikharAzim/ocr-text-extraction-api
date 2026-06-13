# Data Models

The request/response contract, defined as Pydantic models in
[`models/schemas.py`](../models/schemas.py). Pydantic validates these at the
boundary, so an invalid shape is rejected before it reaches any logic, and the
same definitions generate the OpenAPI schema shown at `/docs`.

## 1. Response Model Relationships

How the response models compose. `OCRResponse` is the core; the others either
embed it, wrap it, or stand in for it on error.

```mermaid
classDiagram
    class OCRResponse {
        +bool success
        +str text
        +float confidence
        +int processing_time_ms
        +str message
        +str filename
        +str detected_language
        +TextBlock[] blocks
        +dict metadata
    }
    class TextBlock {
        +str text
        +float confidence
        +BoundingBox bounding_box
    }
    class BoundingBox {
        +int x_min
        +int y_min
        +int x_max
        +int y_max
    }
    class ErrorResponse {
        +bool success
        +str error_message
        +str error_code
        +str filename
    }
    class BatchOCRResponse {
        +bool success
        +Union~OCRResponse,ErrorResponse~[] results
        +int total_images
        +int successful
        +int failed
        +int total_processing_time_ms
    }
    class PDFOCRResponse {
        +bool success
        +str text
        +PageResult[] pages
        +int total_pages_processed
        +int processing_time_ms
        +str message
    }
    class PageResult {
        +int page
        +str text
        +float confidence
    }
    class URLOCRRequest {
        +str url
    }

    OCRResponse "1" *-- "0..*" TextBlock : blocks
    TextBlock "1" *-- "0..1" BoundingBox : bounding_box
    BatchOCRResponse "1" o-- "0..*" OCRResponse : results
    BatchOCRResponse "1" o-- "0..*" ErrorResponse : results
    PDFOCRResponse "1" *-- "0..*" PageResult : pages
```

**Note on `response_model_exclude_none=True`:** every endpoint sets this, so
optional fields that are `None` (e.g. `blocks`, `metadata`, `detected_language`)
are omitted from the JSON entirely rather than sent as `null`. A minimal success
response is therefore just `success` / `text` / `confidence` /
`processing_time_ms` / `message`.

## 2. Which Endpoint Returns What

```mermaid
flowchart LR
    e1["/v1/extract-text"] --> OCRResponse
    e2["/v1/extract-text/batch"] --> BatchOCRResponse
    e3["/v1/extract-text/url"] --> OCRResponse
    e4["/v1/extract-text/pdf"] --> PDFOCRResponse
    e5["any endpoint, on error"] --> ErrorResponse
    e6["/v1/extract-text/url<br/>(request body)"] --> URLOCRRequest

    classDef m fill:#2563eb,stroke:#1e3a8a,color:#fff
    class OCRResponse,BatchOCRResponse,PDFOCRResponse,ErrorResponse,URLOCRRequest m
```

## 3. Internal vs. Wire Models

A deliberate separation: the service layer returns its own dataclasses
(`OCRResult`, `PDFResult`, `PDFPageResult` in
[`services/ocr_service.py`](../services/ocr_service.py)), and the route layer
maps those into the Pydantic wire models. The service never imports the HTTP
schemas.

```mermaid
graph LR
    subgraph svc["Service layer (dataclasses)"]
        OCRResult["OCRResult<br/>text, confidence, ms,<br/>language, blocks, cache_hit"]
        PDFResult["PDFResult<br/>text, pages[], ms"]
    end
    subgraph wire["Wire layer (Pydantic)"]
        OCRResponse2["OCRResponse"]
        PDFOCRResponse2["PDFOCRResponse"]
    end
    OCRResult -->|"_run_ocr maps"| OCRResponse2
    PDFResult -->|"endpoint maps"| PDFOCRResponse2

    classDef ours fill:#2563eb,stroke:#1e3a8a,color:#fff
    class OCRResult,PDFResult,OCRResponse2,PDFOCRResponse2 ours
```

**Why separate them?** The cache stores plain dicts derived from `OCRResult`
(JSON-serializable for Redis), and the HTTP shape can evolve without touching
service logic. `cache_hit` exists on the internal result but is intentionally
not on the wire model — it drives metrics, not the client contract.

## 4. Error Code Catalogue

Every `error_code` the API can return, and what causes it. Codes are stable
strings so clients can branch on them without parsing prose.

| HTTP | `error_code` | Cause | Raised in |
|------|-------------|-------|-----------|
| 400 | `INVALID_CONTENT_TYPE` | MIME type not an allowed image/PDF | `validators.py` |
| 400 | `INVALID_FILE_EXTENSION` | Extension not allowed | `validators.py` |
| 400 | `INVALID_IMAGE_FORMAT` | Pillow says it's not a real allowed image | `validators.py` |
| 400 | `CORRUPTED_IMAGE` | Pillow cannot verify the image | `validators.py` |
| 400 | `INVALID_PDF` | Missing `%PDF-` magic bytes | `validators.py` |
| 400 | `FILE_READ_ERROR` | Upload stream could not be read | `validators.py` |
| 400 | `INVALID_URL` | Bad scheme, private IP, redirect, or non-image | `url_fetcher.py` |
| 400 | `BATCH_SIZE_EXCEEDED` | More than `MAX_BATCH_SIZE` images | `main.py` |
| 400 | `VALIDATION_ERROR` | Generic validation fallback (batch) | `main.py` |
| 401 | `MISSING_API_KEY` | Auth enabled, no `X-API-Key` header | `auth.py` |
| 401 | `INVALID_API_KEY` | Auth enabled, key not recognized | `auth.py` |
| 413 | `FILE_TOO_LARGE` | File exceeds `MAX_FILE_SIZE_MB` | `validators.py` |
| 413 | `REQUEST_TOO_LARGE` | Body exceeds `MAX_REQUEST_BODY_MB` | `main.py` middleware |
| 503 | `SERVICE_UNAVAILABLE` | Vision quota/unavailable (retryable) | `ocr_service.py` |
| 500 | `INTERNAL_ERROR` | Any unhandled exception (logged) | `main.py` |

See [02-request-flow.md §7](02-request-flow.md#7-error-handling-strategy) for
how these map from exceptions to status codes.
