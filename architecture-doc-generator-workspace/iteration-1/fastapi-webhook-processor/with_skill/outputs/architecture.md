# Architecture

This document describes the internal architecture of the Stripe Webhook Processor service. It is the authoritative guide for new contributors and maintainers — written to explain not just what the system does, but what it deliberately refuses to do at each layer.

The system ingests signed webhook events from Stripe, validates and enriches them through a typed processing pipeline, persists enriched payment events to PostgreSQL, retries failed writes via a Celery background worker, and exposes read-only metrics to a React monitoring dashboard.

---

## Bird's Eye View

Stripe sends a signed HTTP `POST` to this service for every payment lifecycle event (charge succeeded, payment failed, refund issued, etc.). The service's job is to receive those events reliably, verify they are authentic, normalize them into a canonical `PaymentEvent` shape, persist them durably, and make them queryable by operators.

The **ground state** — the data that must arrive from outside — is a raw Stripe webhook payload with a valid `Stripe-Signature` header. Everything else is derived: the normalized event shape, the enriched metadata fields, the retry queue entries, and the dashboard metrics are all computed products of that raw input. Nothing in the system generates payment data; it only transforms and stores what Stripe sends.

Callers interact with the system in two ways: Stripe pushes events via `POST /webhooks`, and the React dashboard polls read endpoints (`GET /events`, `GET /metrics`). The dashboard is a consumer, never a writer.

```mermaid
graph TD
    Stripe["Stripe Platform"]
    API["src/api/\nFastAPI Routes\n(HTTP Boundary)"]
    Processors["src/processors/\nValidation + Enrichment\nPipeline"]
    Storage["src/storage/\nSQLAlchemy Models\n+ Repositories"]
    Workers["src/workers/\nCelery Retry Tasks"]
    DB[("PostgreSQL")]
    Queue[["Celery / Redis\nMessage Queue"]]
    Frontend["frontend/\nReact Dashboard"]

    Stripe -->|"POST /webhooks\nsigned event payload"| API
    API -->|"raw event"| Processors
    Processors -->|"enriched PaymentEvent"| Storage
    Storage -->|"persists to"| DB
    Storage -->|"enqueues failed event"| Queue
    Queue -->|"retry job"| Workers
    Workers -->|"re-runs pipeline"| Processors
    Frontend -->|"GET /events, /metrics"| API
    DB -->|"query results"| API
```

---

## Code Map

### `src/api/`

This is the HTTP entry point for the entire system. FastAPI route handlers live here: one for the Stripe webhook receiver (`POST /webhooks`) and read-only endpoints for the dashboard (`GET /events`, `GET /metrics`). The `api` layer is also where Stripe signature verification middleware runs — every inbound webhook is authenticated here before any processing logic touches it.

The `api` layer translates between HTTP concerns (headers, status codes, request bodies) and internal domain objects. It hands a validated raw payload to `processors` and gets back an `EnrichedPaymentEvent`. It does not interpret what is in that event.

This is an **API Boundary**. All external callers — Stripe and the React dashboard — communicate through this layer and only this layer. Code below this boundary has no concept of HTTP, headers, or request/response shapes.

**Architecture Invariant:** `src/api/` never calls `src/storage/` directly for writes. All persistence flows through `src/processors/` first. This ensures no event is ever stored without passing the validation and enrichment pipeline.

**Architecture Invariant:** The webhook route always returns `200 OK` to Stripe once the event is accepted for processing (even if the downstream DB write is delegated to the retry queue). Returning non-2xx to Stripe causes it to retry delivery, leading to duplicate processing. This contract is enforced at the route level, not left to the caller.

---

### `src/processors/`

This is the processing pipeline: two sequential stages — validation, then enrichment. Validation checks the HMAC signature (delegated from the API layer as a pre-parsed payload), enforces the expected Stripe event schema, and rejects malformed events. Enrichment normalizes the raw Stripe payload into the canonical `PaymentEvent` shape used throughout the system: it extracts fields, resolves type codes to human-readable labels, and attaches processing metadata (received-at timestamp, source IP, etc.).

The pipeline accepts a raw Stripe event dict and returns a typed `EnrichedPaymentEvent` dataclass. There is no other output. Validation failures raise typed exceptions that the `api` layer catches and converts to HTTP responses.

**Architecture Invariant:** `src/processors/` has no I/O. It does not read from or write to the database, does not call external APIs, and does not interact with the queue. It is a pure transformation layer. If you need to fetch additional data to enrich an event, that data must be passed in — not fetched here.

**Architecture Invariant:** The enrichment stage never silently drops fields. If a Stripe event shape changes and an expected field is missing, enrichment raises a typed `EnrichmentError`, not a `KeyError`. Silent field loss in payment data is a compliance risk.

---

### `src/storage/`

Two sub-concerns live here: ORM models and repository classes.

The **models** (`models/`) define the SQLAlchemy ORM layer — the `PaymentEvent` table schema, indexes, and column types. Models are the only place that knows what PostgreSQL columns look like. They do not contain business logic.

The **repositories** (`repositories/`) provide a query abstraction over the models. Repository methods accept and return domain objects (`EnrichedPaymentEvent`, not raw SQLAlchemy rows), hiding ORM implementation details from the layers above. The repositories also own the retry enqueue logic: if a write fails, the repository — not the route handler — enqueues the retry job.

This is an **API Boundary** for persistence. Code above this line works with domain objects. Code below works with database rows.

**Architecture Invariant:** `src/storage/` never imports from `src/processors/` or `src/api/`. The dependency arrow points one way: `api` → `processors` → `storage`. Storage has no knowledge of how an event was validated or what route received it.

**Architecture Invariant:** Repository methods are the only location where database sessions are managed. No other module opens, commits, or rolls back a SQLAlchemy session. This prevents session leaks and ensures transaction boundaries are predictable.

---

### `src/workers/`

Celery task definitions live here. The single primary task is the retry worker: it dequeues a `(raw_event, attempt_number)` job from Redis, re-runs the full processing pipeline (`src/processors/`), and attempts to persist via `src/storage/`. Exponential backoff and max-retry logic are enforced here.

The worker layer re-uses the same pipeline as the synchronous path. There is no "retry-specific" validation or enrichment logic. If the pipeline logic changes, retries automatically pick up the change.

**Architecture Invariant:** `src/workers/` does not contain business logic. It is plumbing — pull from queue, call pipeline, push to storage, handle failure. If you find yourself adding conditional event-type handling to a Celery task, it belongs in `src/processors/` instead.

**Architecture Invariant:** Workers communicate their failure state only through the queue (re-enqueue with incremented attempt count or move to dead-letter). They do not write failure records to PostgreSQL directly — that is the repository's responsibility.

---

### `frontend/`

A React single-page application for operator monitoring. It reads from the FastAPI read endpoints to display recent payment events, processing success/failure rates, and retry queue depth. It is entirely read-only — it has no write path and no direct database access.

The frontend is intentionally decoupled from the event ingestion path. A frontend outage does not affect webhook processing.

**Architecture Invariant:** `frontend/` makes no assumptions about the internal data model. It consumes the API response shape as documented, not SQLAlchemy model fields. If the internal schema changes, the API layer is responsible for maintaining the response contract — the frontend should not need to change.

---

### Module Dependency Map

```mermaid
graph LR
    subgraph API_Boundary["API Boundary (src/api/)"]
        style API_Boundary stroke:#f90,stroke-width:3px
        Routes["routes/\nHTTP handlers"]
        Auth["middleware/\nSignature verification"]
    end

    subgraph Processing["Processing Layer (src/processors/)"]
        Validator["validator\nHMAC + schema check"]
        Enricher["enricher\nEvent normalization"]
    end

    subgraph Persistence["Persistence Layer (src/storage/)"]
        Models["models\nSQLAlchemy ORM"]
        Repos["repositories\nQuery abstraction"]
    end

    subgraph WorkerLayer["Worker Layer (src/workers/)"]
        RetryTask["retry_task\nCelery task"]
    end

    subgraph UI["Frontend (frontend/)"]
        Dashboard["React app\nRead-only dashboard"]
    end

    Routes --> Auth
    Routes --> Validator
    Auth --> Validator
    Validator --> Enricher
    Enricher --> Repos
    Repos --> Models
    RetryTask --> Validator
    Dashboard -->|"REST calls"| Routes
```

---

### Request Lifecycle

```mermaid
sequenceDiagram
    participant Stripe
    participant API as src/api/ (FastAPI)
    participant Proc as src/processors/
    participant Store as src/storage/
    participant DB as PostgreSQL
    participant Q as Queue (Redis)
    participant W as src/workers/ (Celery)

    Stripe->>API: POST /webhooks (signed payload)
    API->>API: verify Stripe-Signature header
    alt signature invalid
        API-->>Stripe: 400 Bad Request
    end
    API->>Proc: validate(raw_event)
    Proc->>Proc: schema validation
    Proc->>Proc: enrich event (normalize fields)
    Proc-->>API: EnrichedPaymentEvent
    API->>Store: save(enriched_event)
    Store->>DB: INSERT payment_events
    alt DB write succeeds
        Store-->>API: saved_id
        API-->>Stripe: 200 OK
    else DB write fails
        Store->>Q: enqueue(retry_job, raw_event)
        API-->>Stripe: 200 OK (accepted for retry)
    end

    Note over W,Q: Background retry loop
    Q->>W: dequeue retry_job
    W->>Proc: validate + enrich (re-run pipeline)
    W->>Store: save(enriched_event)
    Store->>DB: INSERT payment_events
```

---

### Payment Event State Machine

```mermaid
stateDiagram-v2
    [*] --> Received : Stripe POST received
    Received --> Validated : signature + schema OK
    Received --> Rejected : invalid signature
    Rejected --> [*]
    Validated --> Enriched : enrichment pipeline runs
    Enriched --> Persisted : DB write succeeds
    Persisted --> [*]
    Enriched --> Queued : DB write fails
    Queued --> Retrying : Celery picks up job
    Retrying --> Persisted : retry succeeds
    Retrying --> Queued : retry fails (backoff)
    Retrying --> DeadLettered : max retries exceeded
    DeadLettered --> [*]
```

---

## Cross-Cutting Concerns

### Testing Strategy

The meaningful test boundary is at the `src/processors/` layer. Because the pipeline is a pure function (no I/O), unit tests can exercise the full validation and enrichment logic with no database or network — just a dict in, a typed object out. This is where the bulk of business logic tests belong.

Integration tests should cover the repository layer with a real (or containerized) PostgreSQL instance. The write path — including the retry-enqueue branch — should be integration-tested here, not in the API layer.

End-to-end tests should fire requests at the running FastAPI app with a Stripe test-mode secret and verify that events land in the database. These are slow and live in a separate CI stage.

A representative unit test looks like this:

```python
def test_enrichment_extracts_amount():
    raw = stripe_fixture("charge.succeeded")
    event = enrich(raw)
    assert event.amount_cents == 2000
    assert event.currency == "usd"
```

Do not test HTTP routing behavior in processor unit tests. Do not test enrichment logic in route integration tests. The layers have clear seams — use them.

---

### Error Handling

The system uses typed exceptions for domain errors. `ValidationError` and `EnrichmentError` are raised inside `src/processors/` and caught in `src/api/` where they are mapped to HTTP responses (`400` for invalid signature, `422` for schema violations). They are never swallowed silently.

Database errors at the `src/storage/` layer are caught by repository methods. A write failure triggers enqueue-for-retry rather than propagating an exception back through the API. This is a deliberate trade-off: Stripe receives a `200 OK` (preventing duplicate delivery) while the system accepts responsibility for eventual consistency.

Worker retry failures increment the attempt counter and re-enqueue with exponential backoff. After a configurable `MAX_RETRIES`, the job is moved to a dead-letter queue and an alert is raised. At no point is a retry failure silently discarded.

There are no bare `except Exception` blocks in the processing pipeline. Each catch is typed. Unhandled exceptions in FastAPI route handlers bubble to the default exception handler, which logs the full traceback and returns `500`.

---

### Observability

Structured logging (JSON lines) is emitted at three key points: event received (with Stripe event ID), event persisted (with internal event ID and latency), and retry enqueued/dequeued (with attempt count). Each log entry carries a `stripe_event_id` field, making it possible to trace a single event through the full pipeline with `grep`.

The `src/api/` layer records request duration and HTTP status code for every webhook POST. These metrics feed the React dashboard's success rate charts.

The Celery worker exposes queue depth and task failure counts via Flower (or a compatible metrics exporter). Queue depth spiking while processing latency stays normal is the primary signal for a database connectivity problem.

No PII from Stripe payloads is written to logs. The `EnrichedPaymentEvent` dataclass strips cardholder name and raw card fields before any log serialization occurs.

---

### Cancellation and Lifecycle

FastAPI handles request lifecycle via Python's async machinery. Long-running route handlers should respect the request connection — if the client disconnects, no further processing is necessary. The webhook route is synchronous and fast (validate → enrich → hand to storage is O(1)), so cancellation is not a concern on the hot path.

Celery workers are gracefully shut down via `SIGTERM`. In-flight tasks are allowed to complete. Tasks that exceed `task_soft_time_limit` are interrupted with a `SoftTimeLimitExceeded` exception, which the retry task catches and re-enqueues rather than aborting silently.

---

### Configuration

Runtime configuration is loaded from environment variables at process start. There is no config file format. The boundary between config and code is strict: if a value changes between deployments (Stripe secret key, DB URL, Redis URL, retry limits), it lives in the environment. If it never changes (event schema field names, HTTP timeout constants), it lives in code.

`src/api/` reads the Stripe webhook signing secret. `src/storage/` reads the database URL. `src/workers/` reads the Redis broker URL and retry parameters. No layer reads configuration it does not own — `src/processors/` has no environment dependencies at all.
