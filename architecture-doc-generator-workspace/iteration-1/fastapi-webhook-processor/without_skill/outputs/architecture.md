# Architecture: Stripe Webhook Processor

## Table of Contents

1. [System Overview](#system-overview)
2. [High-Level Architecture](#high-level-architecture)
3. [Layer Breakdown](#layer-breakdown)
   - [API Layer (`src/api/`)](#api-layer-srcapi)
   - [Processor Layer (`src/processors/`)](#processor-layer-srcprocessors)
   - [Storage Layer (`src/storage/`)](#storage-layer-srcstorage)
   - [Worker Layer (`src/workers/`)](#worker-layer-srcworkers)
   - [Frontend (`frontend/`)](#frontend-frontend)
4. [Data Flow](#data-flow)
   - [Happy Path: Incoming Webhook](#happy-path-incoming-webhook)
   - [Failure Path: Retry Pipeline](#failure-path-retry-pipeline)
5. [Component Interaction Diagram](#component-interaction-diagram)
6. [Database Schema Overview](#database-schema-overview)
7. [Dependency Rules (What Each Layer Does NOT Know About)](#dependency-rules-what-each-layer-does-not-know-about)
8. [Infrastructure & Runtime Topology](#infrastructure--runtime-topology)
9. [Key Design Decisions](#key-design-decisions)
10. [Failure Modes & Mitigations](#failure-modes--mitigations)

---

## System Overview

This service is a Stripe webhook ingestion and processing pipeline. External webhook events from Stripe are received, cryptographically verified, enriched with business context, persisted to PostgreSQL, and made visible through a React monitoring dashboard. Failed events are retried asynchronously by a Celery background worker.

**Primary responsibilities:**

| Responsibility | Owner |
|---|---|
| Receive and authenticate Stripe webhooks | `src/api/` |
| Validate event structure and enrich with metadata | `src/processors/` |
| Persist events and expose queryable read models | `src/storage/` |
| Retry failed events on a schedule | `src/workers/` |
| Display real-time monitoring and event history | `frontend/` |

---

## High-Level Architecture

```mermaid
graph TB
    subgraph External["External Systems"]
        S[Stripe Platform]
        B[Browser / Ops User]
    end

    subgraph Service["Webhook Processor Service"]
        subgraph API["src/api/ — FastAPI"]
            WH[POST /webhooks/stripe]
            REST[GET /events, /events/:id, /stats]
        end

        subgraph Proc["src/processors/"]
            VAL[Signature Validator]
            ENR[Event Enricher]
        end

        subgraph Store["src/storage/"]
            MOD[SQLAlchemy Models]
            REPO[Repositories]
        end

        subgraph Workers["src/workers/"]
            CEL[Celery Worker]
            SCHED[Beat Scheduler]
        end

        subgraph FE["frontend/ — React"]
            DASH[Dashboard SPA]
        end
    end

    subgraph Infra["Infrastructure"]
        PG[(PostgreSQL)]
        RD[(Redis — Broker/Backend)]
    end

    S -->|HTTPS POST + Stripe-Signature header| WH
    B -->|HTTPS| DASH
    DASH -->|REST/JSON| REST

    WH --> VAL
    VAL --> ENR
    ENR --> REPO
    REPO --> MOD
    MOD <-->|SQLAlchemy ORM| PG

    REST --> REPO

    SCHED -->|periodic task dispatch| RD
    RD -->|task queue| CEL
    CEL --> REPO
    CEL -->|retry state update| REPO
```

---

## Layer Breakdown

### API Layer (`src/api/`)

**Role:** The single entry point for all inbound HTTP traffic — both Stripe webhook posts and dashboard REST queries.

**Responsibilities:**
- Parse and lightly validate raw HTTP requests (headers, content-type, body size)
- Extract the raw request body bytes before JSON parsing (required for Stripe signature verification)
- Delegate signature verification to the Processor layer
- Return `200 OK` to Stripe as fast as possible (Stripe retries on timeouts)
- Expose read-only REST endpoints consumed by the React frontend
- Handle HTTP-level errors (400, 401, 422, 500) and translate domain exceptions into appropriate HTTP responses

**Does NOT know about:**
- How Stripe signatures are cryptographically verified (delegated to `src/processors/`)
- What fields are enriched or how business rules are applied
- SQLAlchemy models or database schema details
- Celery task dispatch or retry logic
- Redis broker configuration

**Key endpoints:**

| Method | Path | Description |
|---|---|---|
| `POST` | `/webhooks/stripe` | Ingest a Stripe webhook event |
| `GET` | `/events` | List events with filters (status, type, date range) |
| `GET` | `/events/{event_id}` | Get a single enriched event |
| `GET` | `/stats` | Aggregate counts for dashboard metrics |

---

### Processor Layer (`src/processors/`)

**Role:** The validation and enrichment pipeline. Transforms a raw, untrusted Stripe payload into a verified, enriched domain object ready for storage.

**Responsibilities:**
- Verify the `Stripe-Signature` header using the Stripe webhook signing secret (HMAC-SHA256)
- Reject events with invalid or expired signatures
- Parse and deserialize the verified Stripe event payload into a structured object
- Apply enrichment rules: classify event type, extract relevant metadata (customer ID, amount, currency, idempotency key), attach processing timestamps
- Flag events that fail enrichment rules for manual review
- Produce a normalized `PaymentEvent` domain object that is storage-agnostic

**Does NOT know about:**
- FastAPI, Starlette, or any HTTP framework internals
- How the enriched event will be stored (no SQLAlchemy imports)
- Celery workers or retry scheduling
- PostgreSQL connection strings or Redis configuration
- React frontend or API response shapes

**Pipeline stages:**

```mermaid
flowchart LR
    RAW["Raw HTTP Body\n+ Headers"] --> SV["Stage 1\nSignature\nVerification"]
    SV -->|valid| PD["Stage 2\nPayload\nDeserialization"]
    SV -->|invalid| REJ["Reject\n403"]
    PD -->|known type| EN["Stage 3\nEvent\nEnrichment"]
    PD -->|unknown type| FL["Flag for\nreview"]
    EN -->|enriched| PE["PaymentEvent\ndomain object"]
    EN -->|enrichment error| FL
```

---

### Storage Layer (`src/storage/`)

**Role:** The persistence boundary. Owns all knowledge of the database schema and provides a clean repository interface to the rest of the application.

**Responsibilities:**
- Define SQLAlchemy ORM models (`PaymentEvent`, `RetryAttempt`, `ProcessingLog`)
- Implement repository classes that encapsulate all SQL queries
- Manage database sessions (connection pooling, transaction boundaries, rollback on error)
- Provide typed query methods: `save_event()`, `get_event_by_id()`, `list_events()`, `mark_failed()`, `get_pending_retries()`
- Handle upsert logic for idempotent event processing (prevent duplicate processing of the same Stripe event ID)
- Run and manage Alembic database migrations

**Does NOT know about:**
- HTTP request/response shapes or FastAPI dependencies
- Stripe-specific concepts (signature headers, webhook object structure)
- Celery task definitions or broker topology
- React frontend data requirements
- Business enrichment rules (it stores whatever domain objects it is handed)

**Core models:**

```mermaid
erDiagram
    PaymentEvent {
        uuid id PK
        string stripe_event_id UK
        string event_type
        string status
        jsonb raw_payload
        jsonb enriched_payload
        string customer_id
        int amount_cents
        string currency
        timestamp received_at
        timestamp processed_at
        int retry_count
    }

    RetryAttempt {
        uuid id PK
        uuid payment_event_id FK
        int attempt_number
        string outcome
        text error_message
        timestamp attempted_at
    }

    ProcessingLog {
        uuid id PK
        uuid payment_event_id FK
        string stage
        string result
        jsonb metadata
        timestamp logged_at
    }

    PaymentEvent ||--o{ RetryAttempt : "has"
    PaymentEvent ||--o{ ProcessingLog : "has"
```

---

### Worker Layer (`src/workers/`)

**Role:** Asynchronous background processing for reliability. Decouples retry logic from the synchronous request path.

**Responsibilities:**
- Define Celery task definitions for event retry processing
- Implement retry strategy: exponential backoff, max attempt limits, dead-letter handling
- Query the storage layer for events in `FAILED` or `PENDING` status
- Re-submit events through the Processor layer's enrichment pipeline
- Update event status and log retry outcomes via the Storage layer
- Configure Celery Beat schedule for periodic retry sweeps
- Emit task-level metrics (success rate, queue depth) for observability

**Does NOT know about:**
- FastAPI route definitions or HTTP context
- Stripe webhook signature verification (retried events are already verified and stored)
- SQLAlchemy model internals (uses repository interface only)
- React frontend or dashboard API shapes
- Raw Stripe HTTP payloads (works from persisted enriched domain objects)

**Retry state machine:**

```mermaid
stateDiagram-v2
    [*] --> PENDING : event received
    PENDING --> PROCESSING : worker picks up task
    PROCESSING --> COMPLETED : enrichment + storage succeed
    PROCESSING --> FAILED : error raised
    FAILED --> PENDING : retry scheduled (backoff)
    FAILED --> DEAD_LETTER : max retries exceeded
    COMPLETED --> [*]
    DEAD_LETTER --> [*] : manual intervention required
```

---

### Frontend (`frontend/`)

**Role:** Read-only monitoring dashboard consumed by operations teams. Provides visibility into event processing health.

**Responsibilities:**
- Display a real-time feed of incoming payment events
- Show event detail view with raw and enriched payload comparison
- Render aggregate stats: events per minute, failure rate, retry queue depth
- Allow filtering by event type, status, date range, and customer ID
- Poll or use server-sent events (SSE) for near-real-time updates
- Display retry attempt history for failed events

**Does NOT know about:**
- PostgreSQL schema or SQLAlchemy models
- Celery task internals or Redis broker
- Stripe signing secrets or signature verification
- FastAPI route implementation details (consumes the REST contract only)
- Business enrichment rules (displays what the API returns)

**Component hierarchy:**

```mermaid
graph TD
    App --> Header
    App --> Sidebar
    App --> MainContent

    Sidebar --> FilterPanel

    MainContent --> StatsBar
    MainContent --> EventTable
    MainContent --> EventDetail

    StatsBar --> MetricCard
    EventTable --> EventRow
    EventRow --> StatusBadge
    EventDetail --> PayloadViewer
    EventDetail --> RetryHistory
    EventDetail --> ProcessingTimeline
```

---

## Data Flow

### Happy Path: Incoming Webhook

```mermaid
sequenceDiagram
    participant ST as Stripe
    participant API as src/api/
    participant PR as src/processors/
    participant DB as src/storage/
    participant PG as PostgreSQL

    ST->>+API: POST /webhooks/stripe\n(raw body + Stripe-Signature)
    API->>API: Extract raw bytes before JSON parse
    API->>+PR: validate_and_enrich(raw_body, signature_header)
    PR->>PR: HMAC-SHA256 verify signature
    PR->>PR: Deserialize Stripe event
    PR->>PR: Apply enrichment rules
    PR-->>-API: PaymentEvent domain object
    API->>+DB: repo.save_event(payment_event)
    DB->>DB: Upsert (idempotency on stripe_event_id)
    DB->>PG: INSERT / UPDATE
    PG-->>DB: OK
    DB-->>-API: saved event ID
    API-->>-ST: 200 OK
```

### Failure Path: Retry Pipeline

```mermaid
sequenceDiagram
    participant BS as Celery Beat
    participant RD as Redis
    participant WK as src/workers/
    participant DB as src/storage/
    participant PR as src/processors/
    participant PG as PostgreSQL

    BS->>RD: Dispatch retry_failed_events task (periodic)
    RD->>+WK: Dequeue task
    WK->>+DB: repo.get_pending_retries(limit=100)
    DB->>PG: SELECT WHERE status IN ('FAILED','PENDING') AND retry_count < max
    PG-->>DB: [PaymentEvent rows]
    DB-->>-WK: List[PaymentEvent]

    loop For each failed event
        WK->>WK: Mark event as PROCESSING
        WK->>+PR: re_enrich(stored_payload)
        PR-->>-WK: enriched PaymentEvent
        WK->>+DB: repo.update_event_status(COMPLETED)
        DB->>PG: UPDATE + INSERT RetryAttempt log
        PG-->>DB: OK
        DB-->>-WK: updated
    end

    WK->>DB: repo.mark_dead_letter(events exceeding max retries)
    WK-->>-RD: task ACK
```

---

## Component Interaction Diagram

This diagram shows allowed dependency directions. Arrows point from dependent to dependency.

```mermaid
graph LR
    subgraph Allowed["Allowed Dependency Directions"]
        API -->|imports| PR
        API -->|imports| DB
        WK -->|imports| PR
        WK -->|imports| DB
        FE -->|HTTP only| API
    end

    subgraph Forbidden["Forbidden Dependencies (enforcement boundary)"]
        PR -.->|NEVER imports| DB
        PR -.->|NEVER imports| API
        PR -.->|NEVER imports| WK
        DB -.->|NEVER imports| PR
        DB -.->|NEVER imports| API
        DB -.->|NEVER imports| WK
        WK -.->|NEVER imports| API
    end
```

**Legend:** Solid arrows = allowed. Dashed arrows = explicitly forbidden by layer contract.

---

## Database Schema Overview

PostgreSQL is the single source of truth for all event state. Key design choices:

- `stripe_event_id` carries a unique constraint to guarantee idempotent ingestion
- `raw_payload` (JSONB) preserves the original Stripe payload for auditability
- `enriched_payload` (JSONB) stores the processed domain representation
- `status` is the authoritative processing state used by both API queries and worker retry sweeps
- `retry_count` is incremented atomically to prevent double-retry race conditions

```mermaid
graph LR
    PG[(PostgreSQL)]
    PG --- PE[payment_events]
    PG --- RA[retry_attempts]
    PG --- PL[processing_logs]

    PE -->|FK| RA
    PE -->|FK| PL
```

Migration tooling: **Alembic** — all schema changes version-controlled in `src/storage/migrations/`.

---

## Dependency Rules (What Each Layer Does NOT Know About)

This section is the enforcement contract. Any import that crosses these boundaries is an architecture violation.

| Layer | MUST NOT import from | Rationale |
|---|---|---|
| `src/processors/` | `src/api/`, `src/storage/`, `src/workers/`, `frontend/` | Processors are pure domain logic. They must be testable without a running database, broker, or HTTP server. |
| `src/storage/` | `src/api/`, `src/processors/`, `src/workers/`, `frontend/` | Storage is a dumb persistence layer. It stores and retrieves; it never applies business logic or knows HTTP shapes. |
| `src/workers/` | `src/api/`, `frontend/` | Workers are background consumers. They interact with domain logic (processors) and persistence (storage) but must not couple to the HTTP layer. |
| `src/api/` | `frontend/` | The API server never imports from the SPA. The React app is a separate deployment artifact. |
| `frontend/` | `src/api/`, `src/processors/`, `src/storage/`, `src/workers/` | The frontend is a browser SPA. It communicates exclusively over the REST HTTP contract — it has no Python imports. |

**Special rules:**

- `src/processors/` may import from standard library and third-party libraries (e.g., `stripe`, `pydantic`) but must return plain Python dataclasses or Pydantic models — never SQLAlchemy ORM objects.
- `src/storage/` exposes repository interfaces typed against Pydantic domain models, not raw ORM objects, so callers never couple to SQLAlchemy internals.
- `src/workers/` must treat `src/processors/` as a pipeline function call and `src/storage/` as a repository interface — it never constructs SQLAlchemy sessions directly.

---

## Infrastructure & Runtime Topology

```mermaid
graph TB
    subgraph Docker Compose / K8s
        subgraph app["App Container(s)"]
            FW[FastAPI + Uvicorn\n:8000]
        end

        subgraph worker["Worker Container(s)"]
            CW[Celery Worker]
            CB[Celery Beat]
        end

        subgraph fe["Frontend Container"]
            NG[Nginx\n:80 / :443]
        end

        subgraph data["Data Tier"]
            PG[(PostgreSQL\n:5432)]
            RD[(Redis\n:6379)]
        end
    end

    LB[Load Balancer / Reverse Proxy] --> FW
    LB --> NG
    FW <--> PG
    FW <--> RD
    CW <--> PG
    CW <--> RD
    CB --> RD
    NG -->|API calls| FW
```

**Scaling notes:**
- FastAPI workers scale horizontally (stateless — no in-process state)
- Celery workers scale horizontally (Redis broker handles work distribution)
- Celery Beat runs as a **single instance** (only one scheduler should emit periodic tasks)
- PostgreSQL scales vertically or via read replicas for dashboard queries
- Redis is used for Celery broker and result backend; can be replaced with RabbitMQ for the broker if needed

---

## Key Design Decisions

### 1. Raw Body Preservation in API Layer
Stripe signature verification requires the exact raw bytes of the request body before any JSON parsing. The API layer must read `request.body()` and pass it to the processor before any framework deserialization occurs. FastAPI's automatic Pydantic body parsing must be bypassed for the webhook endpoint.

### 2. Idempotent Ingestion via Stripe Event ID
Stripe may deliver the same event more than once. The `stripe_event_id` unique constraint in PostgreSQL guarantees that duplicate deliveries result in an upsert rather than duplicate rows. This is enforced at the storage layer, not the API layer.

### 3. Synchronous Acknowledgement, Asynchronous Processing
The webhook endpoint returns `200 OK` to Stripe as soon as the event is persisted (or determined to be a duplicate). Heavy downstream processing (further enrichment, downstream notifications) happens via the worker, not in the request path. This keeps p99 latency low and prevents Stripe from marking the endpoint as unhealthy due to processing timeouts.

### 4. Processors Return Domain Objects, Not ORM Objects
The processor layer's output is a Pydantic `PaymentEvent` model — not a SQLAlchemy model. This decouples the validation and enrichment logic from the persistence layer entirely, making processors unit-testable without a database connection.

### 5. Repository Pattern in Storage Layer
All SQL is encapsulated behind repository interfaces. No other layer ever constructs a SQLAlchemy `Session` or writes raw SQL. This means the database can be swapped (e.g., to a NoSQL store) by replacing only the storage layer.

### 6. Celery Beat as Single Scheduler
Retry sweeps are scheduled by Celery Beat rather than cron jobs or APScheduler, so the schedule is part of the application code and version-controlled. Beat must be deployed as exactly one instance to avoid duplicate task dispatch.

---

## Failure Modes & Mitigations

| Failure Mode | Detection | Mitigation |
|---|---|---|
| Stripe delivers duplicate event | Unique constraint violation on `stripe_event_id` | Storage layer performs upsert; returns existing event ID to API without error |
| Stripe signature invalid (replay attack, misconfigured secret) | HMAC verification failure in processor | Return `403 Forbidden`; log rejection with timestamp and partial signature for audit |
| Stripe payload contains unknown event type | Deserialization in processor | Flag event as `UNRECOGNIZED`; persist raw payload for manual review; do not raise 500 |
| PostgreSQL connection failure during ingestion | SQLAlchemy connection pool exception | Return `503 Service Unavailable` to Stripe; Stripe will retry with backoff |
| Redis unreachable (worker cannot pick up tasks) | Celery connection error on task dispatch | Events persist as `FAILED` in PostgreSQL; Beat will re-dispatch when Redis recovers |
| Worker crashes mid-retry | Celery task not ACKed | Celery requeues unacknowledged tasks after visibility timeout; idempotency prevents double-apply |
| Max retries exceeded | `retry_count >= MAX_RETRIES` in worker | Event moved to `DEAD_LETTER` status; dashboard surfaces it for manual triage |
| Enrichment rule error for valid event | Exception in enrichment stage | Event stored as `FAILED` with error metadata in `processing_logs`; eligible for retry |
| Dashboard API returns stale data | Polling interval / cache | Acceptable for operational monitoring; SSE or WebSocket upgrade path available if near-real-time is required |
