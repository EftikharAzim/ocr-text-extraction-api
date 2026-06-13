# Architecture

## 1. System Context

Where this service sits between its users and the OCR engine it wraps. The API
owns validation, security, caching, and orchestration; it does **no OCR itself**
— that is delegated to Google Cloud Vision.

```mermaid
graph LR
    user["Client<br/>(browser, mobile, CLI, backend)"]
    api["OCR Text Extraction API<br/>(FastAPI on Cloud Run)"]
    vision["Google Cloud<br/>Vision API"]
    redis[("Redis / Memorystore<br/>(optional)")]
    url_src["Public image URLs<br/>(extract-text/url)"]

    user -->|"HTTPS: upload image / PDF / URL"| api
    api -->|"text detection<br/>(image & PDF bytes)"| vision
    vision -->|"text + confidence + language"| api
    api -.->|"shared cache &<br/>rate-limit counters"| redis
    api -->|"fetch (SSRF-guarded)"| url_src
    api -->|"JSON response"| user

    classDef ours fill:#2563eb,stroke:#1e3a8a,color:#fff
    classDef ext fill:#e5e7eb,stroke:#9ca3af,color:#111
    class api ours
    class vision,redis,url_src,user ext
```

**Key point:** the value this service adds over calling Vision directly is
everything *around* the OCR call — input validation, abuse protection, response
shaping, caching, and a stable versioned contract. Vision is a replaceable
dependency behind the `OCRService` boundary.

## 2. Container / Component View

Inside the FastAPI process. Requests flow top-to-bottom through middleware,
routing, and validation before reaching the service layer that calls Vision.

```mermaid
graph TD
    subgraph client["Client"]
        c["HTTP request"]
    end

    subgraph app["FastAPI Application (main.py)"]
        subgraph mw["Middleware chain"]
            bsg["Body-size guard"]
            rid["Request-ID + metrics"]
            cors["CORS (optional)"]
        end
        rl["Rate limiter<br/>(slowapi)"]
        auth["API-key auth<br/>(optional dependency)"]
        routes["Routers<br/>/v1/* and unversioned alias"]
        helpers["Endpoint helpers<br/>_run_ocr / _process_batch_item"]
    end

    subgraph val["Validation & fetch (utils/)"]
        fv["FileValidator<br/>image + PDF"]
        uf["url_fetcher<br/>SSRF guard"]
    end

    subgraph svc["Service layer (services/)"]
        ocr["OCRService<br/>async, semaphore, cache"]
    end

    subgraph support["Cross-cutting (utils/, config/, logger)"]
        cache["cache<br/>LRU or Redis"]
        proc["processing<br/>text cleanup + metadata"]
        metrics["metrics"]
        cfg["settings"]
        log["logger"]
    end

    vision["Google Cloud Vision API"]

    c --> bsg --> rid --> cors --> rl --> auth --> routes --> helpers
    helpers --> fv
    helpers --> uf
    helpers --> ocr
    helpers --> proc
    ocr --> cache
    ocr --> vision
    ocr --> metrics
    routes -.reads.-> cfg
    app -.writes.-> log

    classDef ours fill:#2563eb,stroke:#1e3a8a,color:#fff
    classDef ext fill:#e5e7eb,stroke:#9ca3af,color:#111
    class ocr,routes,helpers,fv,uf,cache,proc ours
    class vision ext
```

## 3. Layering

The codebase follows a deliberate layering. Dependencies point **downward
only** — an upper layer may call the one below it, never the reverse. This is
what keeps Vision swappable and the routes testable.

```mermaid
graph TD
    L1["<b>Transport</b> — main.py<br/>routing, middleware, HTTP status mapping"]
    L2["<b>Validation</b> — utils/validators, utils/url_fetcher<br/>reject bad input before any paid work"]
    L3["<b>Service</b> — services/ocr_service<br/>orchestrate Vision, cache, backpressure"]
    L4["<b>Integration</b> — Google Cloud Vision SDK"]
    L5["<b>Support</b> — config, logger, models, utils/(cache, metrics, processing, auth)"]

    L1 --> L2 --> L3 --> L4
    L1 -.uses.-> L5
    L3 -.uses.-> L5

    classDef layer fill:#1e293b,stroke:#0f172a,color:#fff
    class L1,L2,L3,L4,L5 layer
```

**Why it matters:** an endpoint never talks to Vision directly, and the service
never knows about HTTP. You can unit-test `OCRService` with a mocked Vision
client (see `tests/test_ocr_service.py`) and test the routes with a mocked
`OCRService` (see `tests/test_features.py`) — the two seams that make the whole
suite runnable without Google credentials.

## 4. Deployment Topology

How it runs in production on Cloud Run, and where the optional shared state
lives.

```mermaid
graph TD
    lb["Cloud Run HTTPS endpoint<br/>(managed load balancer + TLS)"]

    subgraph autoscale["Cloud Run service (autoscaled 0..N)"]
        i1["Instance 1<br/>uvicorn + app"]
        i2["Instance 2<br/>uvicorn + app"]
        iN["Instance N<br/>..."]
    end

    redis[("Memorystore (Redis)<br/>shared cache + rate limits")]
    vision["Google Cloud Vision API"]
    logs["Cloud Logging<br/>(structured JSON)"]
    sm["Service-account identity<br/>(Vision permission)"]

    lb --> i1 & i2 & iN
    i1 & i2 & iN -->|"REDIS_URL set"| redis
    i1 & i2 & iN --> vision
    i1 & i2 & iN -->|"stdout"| logs
    i1 & i2 & iN -.auth.-> sm

    classDef ours fill:#2563eb,stroke:#1e3a8a,color:#fff
    classDef ext fill:#e5e7eb,stroke:#9ca3af,color:#111
    class i1,i2,iN ours
    class redis,vision,logs,sm,lb ext
```

**Single vs. multi-instance:** without `REDIS_URL`, each instance has its own
in-memory cache and its own rate-limit counters — correct only when running one
instance. With `REDIS_URL`, both become shared and the limits/cache behave
correctly under autoscaling. This is the single most important production knob.

## 5. Key Design Decisions

Each decision below is a place where a reviewer might reasonably ask "why?".
These are the answers — including the trade-off accepted.

| # | Decision | Why | Trade-off accepted |
|---|----------|-----|--------------------|
| D1 | **Wrap Vision, don't build OCR** | OCR accuracy is a solved, commoditized problem; the differentiator is the API around it | Per-call cost + hard dependency on one vendor |
| D2 | **Run the sync Vision SDK via `asyncio.to_thread`** | The SDK call is blocking (~1–2s); on the event loop it would freeze the whole instance | Thread-pool overhead; must bound concurrency (see D3) |
| D3 | **Per-instance semaphore around Vision calls** | A burst of requests would otherwise stampede the Vision quota into a wall of 503s | Adds queueing latency under load instead of failing fast |
| D4 | **Pluggable cache (in-memory LRU ↔ Redis)** | Single instance needs no infra; scale needs shared state. Same interface, swapped by config | Two code paths to maintain and test |
| D5 | **Cache/Redis failures fail _open_** | A cache outage must degrade to "slower", never to "down" | A flaky Redis silently stops helping with no hard error |
| D6 | **Validate before calling Vision** (size, MIME, magic bytes) | Every Vision call costs money; reject junk for free first | Extra CPU on the happy path (Pillow open, byte checks) |
| D7 | **SSRF guard on URL input** (reject private IPs, no redirects) | A naive fetch lets callers reach internal/metadata endpoints | Cannot follow legitimate redirects; user must give final URL |
| D8 | **Strip GPS EXIF by default** | Uploaded photos can leak location; echoing it back is a privacy footgun | Opt-in flag needed for the rare caller who wants it |
| D9 | **Versioned router (`/v1`) + unversioned alias** | New clients get a stable contract; old clients don't break | Two mounted routes; the alias is hidden from the schema |
| D10 | **Optional API-key auth (env-driven)** | Demo stays open; production can lock down without code change | Env-var keys don't scale to per-user billing (needs a key store) |
| D11 | **Structured JSON logging + request IDs** | Cloud Logging indexes fields; request IDs correlate a request's log lines | Slightly noisier than plain text for local dev (hence `LOG_FORMAT`) |

See [02-request-flow.md](02-request-flow.md) for how these play out on a live
request, and [04-module-guide.md](04-module-guide.md) for where each lives in
the code.
