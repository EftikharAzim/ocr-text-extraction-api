# Request Flow

How a request travels through the system. Start with the flowchart for the
control-flow overview, then read the sequence diagrams for the timing of each
endpoint.

## 1. End-to-end Flowchart

The decision path for `POST /v1/extract-text`, from arrival to response. Every
rejection point returns a typed `ErrorResponse`; the green path reaches Vision.

```mermaid
flowchart TD
    start(["Request arrives"]) --> body{"Body size ≤<br/>MAX_REQUEST_BODY_MB?"}
    body -->|no| e413["413 REQUEST_TOO_LARGE"]
    body -->|yes| rid["Assign request ID<br/>start latency timer"]
    rid --> rate{"Within rate<br/>limit?"}
    rate -->|no| e429["429 rate limited"]
    rate -->|yes| auth{"API key valid?<br/>(if auth enabled)"}
    auth -->|no| e401["401 MISSING/INVALID_API_KEY"]
    auth -->|yes| val{"File valid?<br/>size · MIME · ext · magic bytes"}
    val -->|no| e400["400 validation error"]
    val -->|yes| ckey["Compute cache key<br/>sha256(bytes)+opts"]
    ckey --> cache{"Cache hit?"}
    cache -->|yes| hit["Return cached result<br/>cache_hit = true"]
    cache -->|no| sem["Acquire Vision semaphore<br/>(may queue)"]
    sem --> vision["Call Vision in worker thread"]
    vision --> verr{"Vision OK?"}
    verr -->|"quota / unavailable"| e503["503 SERVICE_UNAVAILABLE"]
    verr -->|"other error"| e500["500 INTERNAL_ERROR"]
    verr -->|ok| store["Store in cache"]
    store --> post["Post-process:<br/>clean text? metadata? blocks?"]
    hit --> post
    post --> resp(["200 OCRResponse<br/>+ X-Request-ID header"])

    classDef err fill:#fee2e2,stroke:#dc2626,color:#111
    classDef ok fill:#dcfce7,stroke:#16a34a,color:#111
    class e400,e401,e413,e429,e500,e503 err
    class resp,hit ok
```

## 2. Sequence — Single Image (cache miss)

The full happy path with every collaborator, including the thread hop that
keeps the event loop free.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant MW as Middleware
    participant EP as extract_text (route)
    participant V as FileValidator
    participant S as OCRService
    participant Ca as Cache
    participant TH as Worker thread
    participant G as Google Vision

    C->>MW: POST /v1/extract-text (image)
    MW->>MW: body-size guard, request-ID, rate limit, auth
    MW->>EP: dispatch
    EP->>V: validate_file(image)
    V-->>EP: validated bytes (or 4xx)
    EP->>S: extract_text(bytes, opts)
    S->>Ca: get(cache_key)
    Ca-->>S: miss
    S->>S: acquire semaphore
    S->>TH: to_thread(_extract_sync)
    TH->>G: document_text_detection(timeout)
    G-->>TH: text + confidence + language
    TH-->>S: OCRResult
    S->>Ca: put(cache_key, result)
    S-->>EP: OCRResult
    EP->>EP: clean / metadata / blocks (as requested)
    EP-->>MW: OCRResponse
    MW-->>C: 200 JSON + X-Request-ID
```

## 3. Sequence — Cache Hit

When the same image + options arrive again, Vision is never touched. This is
the sub-5ms path and the reason the cache exists.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant EP as extract_text (route)
    participant S as OCRService
    participant Ca as Cache
    participant M as metrics

    C->>EP: POST /v1/extract-text (same image)
    EP->>S: extract_text(bytes, opts)
    S->>Ca: get(cache_key)
    Ca-->>S: HIT (stored dict)
    S->>M: record_cache_hit()
    S-->>EP: OCRResult(cache_hit=true)
    EP-->>C: 200 JSON (no Vision call)
```

## 4. Sequence — Batch (concurrent)

The batch endpoint fans out with `asyncio.gather`, so N images are in flight at
once (bounded by the Vision semaphore). One image failing does not sink the
others — each returns its own success/error object, in upload order.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant EP as extract_text_batch
    participant P1 as _process_batch_item #1
    participant P2 as _process_batch_item #2
    participant S as OCRService
    participant G as Google Vision

    C->>EP: POST /v1/extract-text/batch (img1, img2)
    EP->>EP: reject if count > MAX_BATCH_SIZE
    par concurrently
        EP->>P1: process(img1)
        P1->>S: extract_text(img1)
        S->>G: detection
        G-->>S: result
        S-->>P1: OCRResult
    and
        EP->>P2: process(img2)
        P2->>S: extract_text(img2)
        S-->>P2: ErrorResponse (e.g. invalid file)
    end
    P1-->>EP: result #1 (success)
    P2-->>EP: result #2 (error)
    EP->>EP: count successful / failed
    EP-->>C: 200 BatchOCRResponse (order preserved)
```

## 5. Sequence — PDF

PDF uses Vision's file-annotation API instead of image detection, and returns
per-page results. Only the first `MAX_PDF_PAGES` (5) pages are processed — a
hard limit of Vision's synchronous endpoint.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant EP as extract_text_from_pdf
    participant V as FileValidator
    participant S as OCRService
    participant G as Google Vision

    C->>EP: POST /v1/extract-text/pdf (pdf)
    EP->>V: validate_pdf(pdf)
    V->>V: size · content-type · %PDF magic bytes
    V-->>EP: validated bytes (or 4xx)
    EP->>S: extract_text_from_pdf(bytes)
    S->>S: acquire semaphore
    S->>G: batch_annotate_files(first 5 pages)
    G-->>S: per-page annotations
    S-->>EP: PDFResult(pages[])
    EP->>EP: optionally clean text and build page list (note 5-page cap)
    EP-->>C: 200 PDFOCRResponse
```

## 6. Sequence — URL (SSRF guard)

The URL endpoint adds a fetch step with a security gate **before** any network
connection: the hostname is resolved and every resulting IP checked against
private/reserved ranges; redirects are refused.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant EP as extract_text_from_url
    participant U as url_fetcher
    participant DNS as DNS resolver
    participant Web as Public URL
    participant S as OCRService

    C->>EP: POST /v1/extract-text/url {url}
    EP->>U: fetch_image(url)
    U->>U: scheme is http/https?
    U->>DNS: resolve hostname
    DNS-->>U: IP addresses
    U->>U: reject if any IP is private/loopback/link-local/reserved
    U->>Web: GET (no redirects, size-capped stream)
    Web-->>U: image bytes (or reject on redirect / bad type)
    U-->>EP: bytes (or InvalidURLError -> 400)
    EP->>S: extract_text(bytes, opts)
    S-->>EP: OCRResult
    EP-->>C: 200 OCRResponse
```

## 7. Error Handling Strategy

How exceptions map to HTTP status codes. The principle: validation and client
mistakes are `4xx` (the caller can fix them), dependency problems are `5xx`
(the caller should retry), and batch isolates failures per-item.

```mermaid
flowchart TD
    raise["Something goes wrong"] --> type{"What kind?"}
    type -->|"HTTPException<br/>(validation)"| h["Pass through<br/>400 / 413 / 401"]
    type -->|"ServiceUnavailableError<br/>(quota/unavailable)"| s["503 SERVICE_UNAVAILABLE<br/>(retryable)"]
    type -->|"InvalidURLError"| u["400 INVALID_URL"]
    type -->|"any other Exception"| g["500 INTERNAL_ERROR<br/>(logged with stack trace)"]

    subgraph batch["In batch mode"]
        b["Each item's exception is caught<br/>and returned as an ErrorResponse<br/>— the batch still returns 200"]
    end

    classDef c4 fill:#fef9c3,stroke:#ca8a04,color:#111
    classDef c5 fill:#fee2e2,stroke:#dc2626,color:#111
    class h,u c4
    class s,g c5
```
