# Architecture — Magpie: AI Cost Visibility Dashboard

> A trustworthy, real-time view of where AI spend goes — by vendor, model, customer,
> employee, service, and AI pillar — built by extending a proven normalization and
> pricing core into a continuous cost-observability platform.

- **Status:** Spec-complete, pre-implementation
- **Last updated:** 2026-06-01
- **Source specs:** `specs/0001` through `specs/0009`
- **Design references:** `docs/architecture.md`, `docs/brex-com-journal-magpie-ai-cost-visibility-dashboard.md`

---

## Table of Contents

1. [Bird's Eye View](#1-birds-eye-view)
2. [Code Map — Major Components](#2-code-map--major-components)
3. [Data Flow Diagrams](#3-data-flow-diagrams)
4. [Component Deep-Dives](#4-component-deep-dives)
   - 4.1 [Ingestion Pipeline](#41-ingestion-pipeline)
   - 4.2 [Normalization Layer](#42-normalization-layer)
   - 4.3 [Pricing Engine](#43-pricing-engine)
   - 4.4 [Attribution Engine](#44-attribution-engine)
   - 4.5 [Storage Layer](#45-storage-layer)
   - 4.6 [Read API](#46-read-api)
   - 4.7 [Dashboard Frontend](#47-dashboard-frontend)
5. [Key Architecture Invariants](#5-key-architecture-invariants)
6. [Cross-Cutting Concerns](#6-cross-cutting-concerns)
   - 6.1 [Error Handling](#61-error-handling)
   - 6.2 [Testing Strategy](#62-testing-strategy)
   - 6.3 [Security](#63-security)
   - 6.4 [Observability](#64-observability)
7. [Spec-to-Milestone Map](#7-spec-to-milestone-map)
8. [Repository Layout](#8-repository-layout)

---

## 1. Bird's Eye View

Magpie solves one problem: **companies spend on AI across many vendors — each exposing usage data at different granularities — and the result is a number nobody trusts.** Some vendors provide per-call token and customer detail; others give only daily aggregates; some deliver nothing but an invoice PDF. Attribution is inconsistent, pricing assumptions drift, and tool-use costs are invisible.

The system answers, on demand and with trustworthy data: **Where is our AI spend going?**

### What it does

1. **Ingests** heterogeneous usage and cost data from every source (AWS Bedrock, LLM Gateway, OpenAI/Codex, Anthropic, Cursor, CSV invoices) into one unified pipeline.
2. **Normalizes** divergent vendor formats into a single `CostEvent` record.
3. **Prices** token usage into dollars — cache-aware, tool-use-aware, reasoning-aware.
4. **Attributes** every cost to a vendor, model, service, caller, customer, employee, and AI pillar.
5. **Exposes** all of this through a REST API and a drill-down web dashboard.

### What it does not do

- It does not call models or run inference — it ingests records that other systems produced.
- No billing enforcement or budget management in v1 (anomaly alerts are M5 roadmap).
- No multi-tenant SaaS — single-org internal tool first.

### The four layers

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  SOURCES          INGESTION (Python 3.12)      STORE (Postgres)   SERVE    │
│                                                                             │
│  Bedrock    ───►  adapters/  (pull + parse)  ─►  cost_events   ─►  API    │
│  LLM GW     ───►  normalization.py (tokens)     (fact table)      FastAPI  │
│  OpenAI     ───►  pricing.py    (→ $USD)      ─►  daily_rollups            │
│  Anthropic  ───►  attribution.py (dims)                          ─►  Web   │
│  Cursor     ───►  pipeline.py  (orchestrate)     object store     Next.js  │
│  CSV        ───►  scheduler.py  (periodic)       (raw payloads)            │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Tech stack

| Concern | Choice |
|---|---|
| Ingestion language | Python 3.12 + Pydantic v2 + httpx (async) |
| DB / ORM / migrations | Postgres 16 + SQLAlchemy 2.0 (async) + Alembic |
| Scheduling | APScheduler + `ingestion_runs` table |
| Object store | S3-compatible (MinIO locally) |
| Read API | FastAPI |
| Frontend | Next.js (App Router) + TypeScript (strict) + Tailwind + Recharts + TanStack Query |
| Packaging | `uv` (Python), `pnpm` (web) |

---

## 2. Code Map — Major Components

```mermaid
graph TB
    subgraph SOURCES["External Sources"]
        S1[AWS Bedrock]
        S2[LLM Gateway]
        S3[OpenAI / Codex]
        S4[Anthropic]
        S5[Cursor]
        S6[CSV Invoices]
    end

    subgraph INGESTION["ingestion/ — Python Package"]
        SCH[scheduler.py\nAPScheduler periodic pulls]
        ADP[adapters/\nbase · csv_invoice · llm_gateway\nopenai · anthropic · cursor · bedrock]
        NRM[normalization.py\nnormalize_usage() — raw → token fields]
        PRC[pricing.py\ncalculate_cost_breakdown() — tokens → USD]
        ATR[attribution.py\nresolve() — pillar · service · customer · employee]
        PIP[pipeline.py\npull → parse → price → attribute → upsert]
        HTT[http.py\npost_json() retry/backoff]
    end

    subgraph STORE["Storage"]
        PG[(Postgres 16\ncost_events\ndaily_rollups\ndimension tables)]
        OBJ[(Object Store\nS3 / MinIO\nraw payloads)]
        REPO[persistence/\nrepository.py\nupsert + query]
    end

    subgraph API["api/ — FastAPI"]
        RT[routes/\nsummary · timeseries · breakdown\ndrill · debug · leaderboard · export]
        QRY[queries.py\naggregation logic]
        ASCH[api/schemas.py\nPydantic response models]
    end

    subgraph WEB["web/ — Next.js App Router"]
        SHL[AppShell\nsidebar + TimeRangeControls]
        DSH[DashboardPage\nDrillTabs · StatCards · StackedBarChart\nTopEntitiesList · BreakdownTable]
        PLR[PillarPages\nCorporate · Operational · Product]
        DBG[DebugPage\nEntityToggle · TokenBreakdown\nComparedToOrg]
        LBD[LeaderboardPage\nemployee AI spend ranked]
        HOOKS[TanStack Query hooks\nuseTimeseries · useBreakdown · useDebugEntity]
    end

    SOURCES --> ADP
    SCH --> ADP
    ADP --> NRM
    ADP --> OBJ
    NRM --> PRC
    PRC --> ATR
    ATR --> PIP
    PIP --> REPO
    REPO --> PG
    HTT --> ADP

    PG --> QRY
    QRY --> RT
    RT --> ASCH

    ASCH --> HOOKS
    HOOKS --> SHL
    SHL --> DSH
    SHL --> PLR
    SHL --> DBG
    SHL --> LBD
```

---

## 3. Data Flow Diagrams

### 3.1 End-to-End Ingestion Flow

```mermaid
sequenceDiagram
    participant SCH as scheduler.py
    participant ADP as adapter (e.g. openai)
    participant OBJ as Object Store
    participant NRM as normalization.py
    participant PRC as pricing.py
    participant ATR as attribution.py
    participant REPO as repository.py
    participant PG as Postgres

    SCH->>ADP: pull(since, until)
    ADP->>OBJ: archive raw payload → raw_ref
    ADP-->>SCH: AsyncIterator[raw dict]

    loop for each raw record
        SCH->>ADP: parse(raw)
        ADP->>NRM: normalize_usage(raw, model_vendor)
        NRM-->>ADP: token fields populated

        ADP->>PRC: calculate_cost_breakdown(model, tokens…)
        PRC-->>ADP: CostBreakdown {input_cost, cached_cost, output_cost, reasoning_cost, tool_use_cost, total_cost_usd}

        ADP->>ATR: resolve(partial_event)
        ATR-->>ADP: pillar · service · customer_id · employee_id · attribution_status

        ADP->>REPO: upsert(CostEvent)
        REPO->>PG: INSERT … ON CONFLICT (event_id, event_time) DO UPDATE
    end

    REPO->>PG: REFRESH MATERIALIZED VIEW CONCURRENTLY daily_rollups
    SCH->>PG: UPDATE ingestion_runs (rows, status, finished_at)
```

### 3.2 Read Path — Dashboard Query Flow

```mermaid
sequenceDiagram
    participant UI as Next.js Browser
    participant HK as TanStack Query hook
    participant API as FastAPI route
    participant QRY as queries.py
    participant RLU as daily_rollups (Postgres MV)
    participant CE as cost_events (fact table)

    UI->>HK: time range change / tab switch / filter pill
    HK->>API: GET /api/v1/timeseries?group_by=model_vendor&from=…&to=…&granularity=daily
    API->>QRY: build_timeseries_query(params)

    alt aggregate-only metric
        QRY->>RLU: SELECT day, model_vendor, SUM(total_cost_usd) … GROUP BY …
        RLU-->>QRY: bucketed rows
    else per-call metric (cache hit rate, avg cost/call)
        QRY->>CE: SELECT … FROM cost_events WHERE grain='call' …
        CE-->>QRY: call-level rows
    end

    QRY-->>API: result rows
    API-->>HK: TimeseriesResponse (Pydantic)
    HK-->>UI: typed data → StackedBarChart re-renders
```

### 3.3 Data Transformation Chain

```mermaid
flowchart LR
    RAW["Raw vendor payload\n(JSON / CSV / API response)"]
    NORM["Normalized token fields\nprompt_tokens\ncached_prompt_tokens\ncache_write_tokens\ncompletion_tokens\nreasoning_tokens\ntool_use_tokens"]
    PRICED["Cost breakdown\ninput_cost\ncached_cost\noutput_cost\nreasoning_cost\ntool_use_cost\ntotal_cost_usd"]
    ATTRIB["Attributed event\npillar\nservice\ncustomer_id\nemployee_id\nattribution_status"]
    EVENT["CostEvent\n(persisted to Postgres)"]

    RAW -->|normalization.py\nnormalize_usage()| NORM
    NORM -->|pricing.py\ncalculate_cost_breakdown()| PRICED
    PRICED -->|attribution.py\nresolve()| ATTRIB
    ATTRIB -->|repository.py\nupsert| EVENT
```

### 3.4 Attribution Resolution Rules

```mermaid
flowchart TD
    START([Partial CostEvent from parse])
    GW{Source-supplied\ncustomer_id / employee_id?}
    SVC{service key\nin services table?}
    CUS{customer_id\nresolvable?}
    EMP{employee_id\nresolvable?}

    ATTR[attribution_status = attributed]
    PART[attribution_status = partial]
    UNAT[attribution_status = unattributed]

    START --> GW
    GW -->|yes| SVC
    GW -->|no| SVC
    SVC -->|found: pillar + caller→service| CUS
    SVC -->|not found| CUS
    CUS -->|resolved| EMP
    CUS -->|not resolved| EMP
    EMP -->|both customer + employee resolved| ATTR
    EMP -->|one resolved| PART
    EMP -->|neither resolved| UNAT
```

---

## 4. Component Deep-Dives

### 4.1 Ingestion Pipeline

**Location:** `ingestion/pipeline.py`, `ingestion/scheduler.py`

The pipeline is a five-stage chain. Adapters only implement `pull` and `parse`; all shared stages (`price`, `attribute`, `upsert`) are source-agnostic.

```
pull → parse → price → attribute → upsert
 │       │        │         │          │
 │       │        │         │          └─ repository.upsert() idempotent ON CONFLICT
 │       │        │         └─ attribution.resolve(): dims + attribution_status
 │       │        └─ pricing.calculate_cost_breakdown(): tokens → cost_* fields
 │       └─ normalization.normalize_usage(raw, model_vendor): raw → token fields
 └─ raw payload archived to object store; raw_ref recorded
```

**Adapter contract** (`ingestion/adapters/base.py`):
```python
class IngestionAdapter(Protocol):
    source: str
    grain: Grain

    async def pull(self, since: datetime, until: datetime) -> AsyncIterator[dict]:
        """Fetch raw records. Archives raw → object store."""

    def parse(self, raw: dict) -> Iterable[CostEvent]:
        """Map one raw record → partially-filled CostEvent(s)."""
```

**Six adapters, ordered by build priority:**

| Adapter | Grain | Key concern |
|---|---|---|
| `csv_invoice` | invoice | Manual upload + per-vendor YAML column mapping. Cost is authoritative; token fields null. First to build — simplest end-to-end path. |
| `llm_gateway` | call | Richest: product AI calls + customer context + tool-use costs. Closes the largest attribution gap. |
| `openai` (incl. Codex) | call/daily | Usage API; reuses OpenAI normalization. |
| `anthropic` | call/daily | Usage/billing API; handles thinking tokens. |
| `cursor` | daily | Developer tool, employee-level → Corporate AI pillar. |
| `bedrock` | call | Hardest: three-way reconciliation across Bedrock cost + internal invocation logs + CloudWatch, joined by request id / time window. |

**Idempotency:**
- `event_id = sha256(source ":" source_record_id)` when a native id exists.
- Otherwise `sha256(source, event_time, vendor, model, caller, total_tokens)` — deterministic across runs.
- Upsert: `INSERT … ON CONFLICT (event_id, event_time) DO UPDATE` — late-arriving corrections overwrite cleanly.

**Scheduler** (`ingestion/scheduler.py`): APScheduler drives periodic pulls per source. Each run records a row in `ingestion_runs` (source, window, rows, status, error). A dead source degrades the batch with a warning; it does not abort other sources.

---

### 4.2 Normalization Layer

**Location:** `ingestion/normalization.py`

Reused from the `llm-principles-benchmark` project (with extensions). The `normalize_usage()` function is the single entry point for mapping any vendor's raw usage payload to the standard token fields on `CostEvent`.

**Responsibilities:**
- Per-vendor field mapping (OpenAI's nested usage object, Anthropic's `input_tokens`/cache fields, Bedrock's CloudWatch structure).
- Populating `cached_prompt_tokens`, `cache_write_tokens`, `tool_use_tokens`, `reasoning_tokens`.
- Deriving `non_cached_prompt_tokens = prompt_tokens − cached_prompt_tokens` (never negative; invariant enforced).
- Documenting per-provider whether reasoning tokens are already included in the output count (double-count guard for the pricing stage).

**Extension points vs. the benchmark:**
- Added `cache_write_tokens` and `tool_use_tokens` extraction for supporting providers.
- `non_cached_prompt_tokens` is now a derived field rather than caller-computed.

---

### 4.3 Pricing Engine

**Location:** `ingestion/pricing.py`

Extends the reused benchmark `pricing.py` to return a full per-component cost breakdown.

```python
class CostBreakdown(TypedDict):
    input_cost: float
    cached_cost: float
    output_cost: float
    reasoning_cost: float      # NEW — wires the previously-unused reasoning_tokens param
    tool_use_cost: float       # NEW — closes the tool-use attribution gap
    total_cost_usd: float

def calculate_cost_breakdown(
    model: str,
    *, prompt_tokens, cached_prompt_tokens, completion_tokens,
    reasoning_tokens=0, tool_use_tokens=0,
) -> CostBreakdown: ...
```

**Pricing authority rules:**
- `invoice` / `daily` events with vendor-supplied cost → cost is **authoritative**; pricing is bypassed; `is_estimated=False`.
- `call` events with tokens but no vendor cost → computed via `model_catalog`; `is_estimated=True` only when a model-family prefix fallback (not an exact match) was used.

**Runtime pricing table:** `model_catalog` in Postgres is the source of truth for the `PRICING` table. Adding a new model/rate is a row insert — no code change.

**Double-count guard:** When a provider already includes reasoning tokens in its output count (per `normalize_usage` documentation), `reasoning_cost` is folded into `output_cost`, not added separately. This rule is enforced by per-provider assertions in the test suite.

---

### 4.4 Attribution Engine

**Location:** `ingestion/attribution.py`

Resolves the attribution dimensions (`pillar`, `service`, `customer_id`, `employee_id`) for each event and sets `attribution_status`. This is the component that makes the system's hardest problem visible rather than hidden.

**Resolution order:**
1. Use source-supplied dimensions first (e.g., `customer_id` from LLM Gateway, `employee_id` from Cursor).
2. Look up `service → pillar` and `caller → service` from the `services` dimension table.
3. Resolve `customer_id` and `employee_id` from their respective dimension tables.
4. Set `attribution_status`:
   - `attributed` — customer/employee + service/pillar all resolved.
   - `partial` — some dimensions resolved but not all (e.g., usage without a customer).
   - `unattributed` — neither customer nor employee resolvable.

**Backfill:** When dimension table mappings change (e.g., a service is reassigned to a different pillar), a backfill job re-resolves affected events idempotently. It updates only attribution dimensions — never re-prices.

**Three AI Pillars:**

| Pillar | Captures | Primary lens |
|---|---|---|
| `product` | Customer-facing AI features (LLM Gateway calls with customer context) | by customer (cost-to-serve, margin) |
| `operational` | Internal GTM / support / finance workflows | by service / workflow |
| `corporate` | Productivity tools (ChatGPT, Claude) + coding agents (Cursor, Claude Code, Codex) | by employee (leaderboard) |

---

### 4.5 Storage Layer

**Location:** `ingestion/persistence/`

**Fact table — `cost_events`:**
- Wide, monthly range-partitioned on `event_time` (partition key is part of the primary key).
- Primary key: `(event_id, event_time)` — stable upsert key.
- Indexed on: `event_time`, `(pillar, event_time)`, `(model_vendor, event_time)`, `(customer_id, event_time)`, `(employee_id, event_time)`, `(caller, event_time)`, `(attribution_status, event_time)`.

**Fast dashboard reads — `daily_rollups` (materialized view):**
- Aggregates `cost_events` to daily grain by all dimension columns.
- Refreshed `CONCURRENTLY` after each ingestion batch.
- Most API queries read from this view rather than the fact table; per-call metrics (cache-hit rate, avg cost/call) fall back to the fact table.

**Soft dimension tables** (unenforced foreign keys — dirty ingestion never blocks a write):

| Table | Key columns | Purpose |
|---|---|---|
| `customers` | `customer_id`, `display_name`, `segment` | Product AI attribution |
| `employees` | `employee_id`, `display_name`, `email`, `team`, `function`, `manager_id` | Corporate AI leaderboard + org rollups |
| `services` | `service`, `pillar`, `owner_team` | Pillar resolution rules |
| `model_catalog` | `model`, `model_vendor`, pricing rates per mtok | Runtime source for pricing.py |

**Object store (S3-compatible):**
- Stores raw vendor payloads before any transformation.
- Every `CostEvent` carries a `raw_ref` key pointing back to its source record.
- Enables audit, debugging, and re-ingestion without calling vendor APIs again.

---

### 4.6 Read API

**Location:** `api/`

FastAPI application. All endpoints share `from`, `to`, `granularity` (`daily|weekly|monthly`), and optional dimension filters. Response shapes are Pydantic models in `api/schemas.py`, shared with tests.

**Endpoints:**

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/summary` | Stat cards: total spend, today (in-progress + delta), top source |
| `GET /api/v1/timeseries?group_by=<dim>` | Stacked time series for the Costs chart |
| `GET /api/v1/breakdown?dimension=<dim>` | Ranked Top-N list with sparkline + cost/call |
| `GET /api/v1/drill?path=<d1,d2,…>&<filters>` | One hierarchy level for any drill path |
| `GET /api/v1/debug/entity?type=<caller\|model>&name=<…>` | Debug screen: totals, cache-hit rate, token breakdown, compared-to-org |
| `GET /api/v1/leaderboard?metric=<spend\|tokens\|calls>` | Ranked employees |
| `GET /api/v1/breakdown.csv?…` | Streamed CSV export of breakdown/drill/leaderboard |

**Query routing:**
- Aggregate metrics → `daily_rollups` (fast path).
- Per-call metrics (cache hit rate, avg cost/call) → `cost_events` fact table.
- The `compared_to_org` values in the debug response compare the selected entity's metrics against org-wide aggregates from the same time window.

---

### 4.7 Dashboard Frontend

**Location:** `web/`

Next.js (App Router) + TypeScript (strict). TanStack Query hooks manage data fetching, caching, and time-range refetch. Server Components fetch initial data; client components handle interactive state (tab switches, filter pills, metric toggles).

**Component hierarchy:**

```
AppShell
├── DemoModeBanner          "Demo mode: anonymized labels…"
├── Sidebar                 nav: Dashboard · Leaderboard · Pillars · Debug
├── TimeRangeControls       Daily|Weekly|Monthly + 1m|3m|6m|12m|Custom
│
├── DashboardPage           (home + by-model-vendor screens)
│   ├── DrillTabs           Overview · By Model · By API>Model · By Model Vendor>API>Model
│   ├── FilterPills         Anthropic · OpenAI · Unknown · Gemini
│   ├── StatCards           Total Spend · Today · Top Source
│   ├── StackedBarChart     "Costs" / "Costs by Model Vendor"
│   ├── TopEntitiesList     sparkline · $/call · total · expand · Export CSV
│   └── BreakdownTable      period-over-period changes
│
├── PillarPage (×3)         Corporate / Operational / Product
│   └── (reuses DrillTabs + charts, fixed pillar filter, lens swapped)
│
├── DebugPage
│   ├── EntityToggle        Caller | Model + search
│   ├── StatCards           Total Cost · Total Calls · Avg Cost/Call · Cache Hit Rate
│   ├── TokenBreakdownChart Non-cached · Cached · Completion · Reasoning · Tool Use
│   └── ComparedToOrgAverage dual bars: Selected vs Org avg
│
└── LeaderboardPage         employee AI spend, ranked; metric toggle; drill on employee
```

**Shared primitives:** `StackedBarChart`, `StatCard`, `RankedList`, `Sparkline`, `ComparisonBar`, `DimensionTabs`.

**Drill-down → dimension mapping:**

| UI screen / tab | Dimension path |
|---|---|
| By Model | `model` |
| By API > Model | `api → model` |
| By Model Vendor > API > Model | `model_vendor → api → model` |
| By Customer > Model Vendor > Caller | `customer_id → model_vendor → caller` |
| Corporate AI: By Employee > Caller > Model | `employee_id → caller → model` |
| Product AI: By Customer > Model Vendor > Model | `customer_id → model_vendor → model` |
| Debug: Investigate Caller / Model | filter on `caller` or `model` |
| Leaderboard | `GROUP BY employee_id, SUM(total_cost_usd)` |

---

## 5. Key Architecture Invariants

These rules are codified in `specs/constitution.md` and must never be violated by any spec or implementation.

### I-1: One Cost-Event Model

Every source — regardless of vendor, grain, or format — collapses to a single `CostEvent` (spec 0001). There is no per-source special-casing above the ingestion edge. The dashboard is an aggregation layer over that one table.

### I-2: Trustworthy by Construction

Every figure traces to a source record (`raw_ref`) and a pricing basis (`is_estimated`). No silent fabrication of numbers. When a cost figure is estimated via pricing fallback, `is_estimated=True` is set explicitly. When vendor cost is authoritative, pricing is bypassed entirely.

### I-3: Attribution Absence is Visible, Not Hidden

Every `CostEvent` carries `attribution_status` (`attributed` / `partial` / `unattributed`). Unattributable spend is surfaced in the Debug screen's data-quality view with counts and share of total, not dropped or merged into attributed totals. The Leaderboard shows an explicit "Unattributed" row rather than omitting unresolved employees.

### I-4: Graceful Degradation by Grain

`call`, `daily`, and `invoice` grain events coexist in the same fact table. Missing token detail (e.g., invoice-only sources) degrades per-call metrics only — `cost_per_call` is null for invoice/daily-only entities (shown as `—` in the UI). Dollar totals always work regardless of grain.

### I-5: Idempotent Ingestion

All writes upsert on `(event_id, event_time)`. Re-running any source over an overlapping window produces no duplicate rows and no row count change. Re-ingesting identical events is equivalent to a no-op.

### I-6: Layers Do Not Reach Around Each Other

```
ingestion → Postgres → FastAPI read API → Next.js web
```

The web layer talks only to the API. The API talks only to the database. The ingestion layer talks only to the database and object store. No layer reaches around another.

### I-7: Reuse the Proven Core

`normalization.py`, `pricing.py`, and the `NormalizedResult` token model are reused from the `llm-principles-benchmark` project — they are already tested (pytest + hypothesis, 70% coverage floor). The principle is: extend, don't rewrite.

### I-8: YAGNI

Start with Postgres (no OLAP engine), a single worker (no Kafka or message queue), and seed data before real adapters. Scale levers are documented in specs 0008–0009, not pre-built.

---

## 6. Cross-Cutting Concerns

### 6.1 Error Handling

**Ingestion pipeline:**
- A dead provider or network failure degrades the run with a structured warning logged to `ingestion_runs`. It does not abort other sources or fabricate events.
- A total pipeline failure (unrecoverable) stops and surfaces the error; no partial or invented events are emitted.
- Bedrock reconciliation: unmatched usage records load with `attribution_status="partial"` rather than being dropped. This keeps the dollar total accurate while flagging the data quality gap.
- `is_estimated=True` is set explicitly when pricing falls back to a model-family prefix rather than an exact `model_catalog` entry.

**Attribution:**
- Unresolved dimensions are surfaced as `attribution_status="partial"` or `"unattributed"` — never silently set to defaults.
- Backfill is idempotent: re-running it on already-resolved events is a no-op.

**API layer:**
- Invalid query params (`granularity`, `dimension`) → `422` with a descriptive error message.
- Typed response models ensure contracts cannot silently drift between API and frontend.
- Empty time ranges return empty results with the correct shape (not `null` or `500`).

**Frontend:**
- Loading, empty, and error states exist for every data surface (required by spec 0005 FR-7).
- API `5xx` responses show a visible error state, not a silent empty chart.
- `$/call` is hidden (not zero) when an entity has only invoice/daily grain events.

### 6.2 Testing Strategy

**Mandatory TDD** (constitution Article IV): a failing test precedes every implementation.

**Python test layers:**

| Layer | Tool | What it covers |
|---|---|---|
| Unit | pytest + hypothesis | `normalize_usage()` golden tests per provider; `calculate_cost_breakdown()` with known tokens × rates; attribution resolution branches; `event_id` determinism |
| Integration | pytest + real Postgres | Pipeline end-to-end on fixture adapters; idempotent upsert; `daily_rollups` refresh |
| Contract | pytest | Each API endpoint shape matches its Pydantic model on seeded data |
| Property | hypothesis | `CostEvent` round-trips; `non_cached_prompt_tokens` never negative; double-count guard for reasoning |

**Per-provider invariants:**
- Golden fixture: sample raw payload → expected `CostEvent` token fields (all six adapters).
- `is_estimated` flag: True for prefix-fallback pricing, False for exact `model_catalog` match.
- Double-count guard: per-provider assertion that reasoning tokens are not added twice when already included in output count.

**Frontend test layers:**

| Layer | Tool | What it covers |
|---|---|---|
| Component | vitest / testing-library | `StackedBarChart` renders N series; `RankedList` hides `$/call` for invoice-only rows |
| E2E | Playwright | Load dashboard → stat cards, chart, ranked list render from seed; tab switch re-fetches; Export CSV downloads a file; error state on `5xx` |

**Coverage floor:** ≥ 70% (inherited from the benchmark) — enforced in CI as a blocking gate.

**Static analysis:**
- Python: `ruff` (lint), `mypy`/`pyright` (types).
- Web: `tsc --strict` (types), ESLint.
- Both run on every PR; failures block merge.

**Validation:** `make validate` checks spec structure and metadata integrity. Passes on every PR.

### 6.3 Security

- **Secrets:** vendor API keys, database credentials, and object store keys are managed via environment variables / secret manager. `.env` is gitignored and `chmod 600`. No secret is committed; CI scans for them as a blocking gate.
- **Authentication:** SSO/OIDC in front of the web dashboard. Unauthenticated requests are redirected or blocked. `web → api` calls carry verifiable signed service tokens; missing token → `401`.
- **Scope:** v1 is an internal single-org tool. Multi-tenant and per-user RBAC are out of scope.

### 6.4 Observability

**Structured logging:** Every service emits JSON logs with correlation IDs tracing through a full request or ingestion run.

**`ingestion_runs` table:** Records per-source run metadata (source, window, rows ingested, status, error). Surfaced in the Debug screen's data-quality view and queryable for health dashboards.

**Metrics (spec 0009 — M5):**
- Ingestion lag, rows/run, error rate (pipeline health).
- Read API p95 latency.
- Exported Prometheus-style for external collection.

**Anomaly alerts (spec 0009 — M5):**
- Configurable day-over-day / week-over-week spend thresholds per dimension.
- Notifications via Slack / email / webhook.
- Idempotent: a single window fires at most one alert per rule.

**Gateway enforcement (spec 0009 — M5):**
- Product-AI gateway events lacking `customer_id` are quarantined or rejected (configurable policy).
- Quarantined events surface in the data-quality view and are counted as alertable.

---

## 7. Spec-to-Milestone Map

```mermaid
gantt
    title Magpie — Spec & Milestone Dependencies
    dateFormat  YYYY-MM-DD
    axisFormat  %b %Y

    section M0 — Core Engine
    0001 Data Model & Persistence   :s1, 2026-06-01, 14d
    0002 Ingestion Core             :s2, after s1, 14d

    section M1 — Dashboard MVP
    0004 Read API                   :s4, after s1, 14d
    0005 Web Dashboard              :s5, after s4, 14d

    section M2 — Real Adapters
    0003 Source Adapters            :s3, after s2, 28d

    section M3 — Attribution & Debug
    0006 Attribution & Debug        :s6, after s3 s4 s5, 21d

    section M4 — Leaderboard & Export
    0007 Leaderboard & Export       :s7, after s6, 14d

    section Deploy
    0008 Deployment & Infra         :s8, after s5, 28d

    section M5 — Governance
    0009 Observability & Alerts     :s9, after s3 s8, 21d
```

**Dependency graph:**

```
0001 (Data Model)
  ├── 0002 (Ingestion Core)
  │     └── 0003 (Source Adapters)
  │           └── 0006 (Attribution & Debug) ◄─── 0004, 0005
  │                 └── 0007 (Leaderboard & Export)
  │
  └── 0004 (Read API)
        └── 0005 (Web Dashboard)
              └── 0008 (Deployment & Infra)
                    └── 0009 (Observability & Alerts) ◄─── 0003
```

---

## 8. Repository Layout

```
ai-cost-visibility-dashboard/
│
├── ingestion/                      Python package — ingestion pipeline
│   ├── schemas.py                  CostEvent, Pillar, Grain (Pydantic v2)
│   ├── normalization.py            REUSED — normalize_usage() + extensions
│   ├── pricing.py                  REUSED + tool_use_cost, reasoning_cost, CostBreakdown
│   ├── attribution.py              NEW — resolve pillar/customer/employee/service
│   ├── pipeline.py                 NEW — pull → parse → price → attribute → upsert
│   ├── http.py                     REUSED — post_json() retry/backoff
│   ├── scheduler.py                NEW — APScheduler periodic pulls + ingestion_runs
│   ├── adapters/
│   │   ├── base.py                 IngestionAdapter protocol
│   │   ├── csv_invoice.py          Manual upload + YAML column mapping
│   │   ├── llm_gateway.py          Product AI + customer context + tool-use
│   │   ├── openai_billing.py       OpenAI / Codex usage API
│   │   ├── anthropic_billing.py    Anthropic usage/billing + thinking tokens
│   │   ├── cursor.py               Developer tool, employee-level
│   │   └── bedrock.py              Three-way reconciliation (cost + logs + CloudWatch)
│   └── persistence/
│       ├── models.py               SQLAlchemy 2.0 ORM models
│       ├── repository.py           Async upsert + query primitives
│       └── migrations/             Alembic migration scripts
│
├── api/                            FastAPI read API
│   ├── main.py
│   ├── routes/                     summary, timeseries, breakdown, drill, debug, leaderboard, export
│   ├── queries.py                  Aggregation query logic (adapted from benchmark charts.py)
│   └── schemas.py                  Pydantic response models (shared with tests)
│
├── web/                            Next.js App Router dashboard
│   ├── app/                        Route handlers + page components
│   ├── components/                 AppShell, DashboardPage, PillarPage, DebugPage, LeaderboardPage
│   │   └── primitives/             StackedBarChart, StatCard, RankedList, Sparkline, ComparisonBar
│   └── lib/                        API client + TanStack Query hooks
│
├── tests/                          Extends existing pytest + hypothesis suite
│   ├── test_schemas.py
│   ├── test_normalization.py       Golden tests per provider
│   ├── test_pricing.py             Cost breakdown assertions + double-count guard
│   ├── test_attribution.py         Resolution branch tests + backfill idempotency
│   ├── test_pipeline.py            End-to-end integration (real Postgres)
│   └── test_api/                   Contract tests per endpoint
│
├── docker-compose.yml              postgres · minio · api · worker · web
├── Makefile                        validate, test, lint, migrate, seed
├── pyproject.toml                  Python deps (extends benchmark)
└── docs/
    ├── architecture.md             Canonical design reference
    ├── brex-com-journal-…          Brex Eng Blog article (product context)
    └── frontend-design/            Screenshot references (*.jpg)
```

---

*Generated from specs 0001–0009 and docs/architecture.md. No implementation code exists yet — this document describes the intended architecture as specified.*
