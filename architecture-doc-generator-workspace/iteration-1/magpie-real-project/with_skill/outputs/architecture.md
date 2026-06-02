# Architecture — Magpie: AI Cost Visibility Dashboard

> A trustworthy, real-time view of where AI spend goes — by vendor, model, customer,
> employee, service, and AI pillar — built by extending a battle-tested normalization
> and pricing core into a continuous cost-observability platform.

- **Status:** Buildable blueprint (spec-only, pre-implementation)
- **Last updated:** 2026-06-01
- **Design references:** `docs/brex-com-journal-magpie-ai-cost-visibility-dashboard.md`, `docs/frontend-design/*.jpg`
- **Specs:** `specs/constitution.md` is the authoritative invariant set; each `specs/NNNN-*/spec.md` is a concrete implementation contract.

---

## Introduction

Magpie ingests heterogeneous AI usage data from six vendor sources — each with a different format, granularity, and attribution story — normalizes it into a single `CostEvent` record, prices every token into dollars, attributes each event to a vendor, model, pillar, service, customer, and employee, and serves those events through a FastAPI read layer to a Next.js dashboard where teams can drill from total spend down to a single caller's cache-hit rate.

The system is an internal single-org observability tool, not an inference platform. It never calls models; it only accounts for calls that other systems already made.

See `docs/architecture.md` for the original design document, `specs/constitution.md` for the binding invariants, and `specs/README.md` for the milestone-by-milestone build order.

---

## Bird's Eye View

Magpie's **ground state** is a stream of raw vendor payloads: Bedrock usage exports, LLM Gateway call logs, OpenAI billing records, Anthropic usage CSVs, Cursor daily aggregates, and manually uploaded invoices. These are the only facts the system trusts; everything else is derived from them.

Its **derived state** is the `cost_events` Postgres table: one normalized, priced, attributed row per spend event. The `daily_rollups` materialized view is a further derivation — a pre-aggregated rollup refreshed after every ingestion batch, which is what powers 95% of dashboard queries. The remaining 5% — per-call metrics like cache-hit rate — go back to the fact table directly.

The **consumer relationship** is one-directional: the FastAPI read API is a pure query layer over the store. It exposes no write paths to callers. The Next.js dashboard is a pure consumer of the API — it never touches the database directly. Ingestion is the only writer, and it always writes via idempotent upsert.

```mermaid
graph TD
    subgraph Sources["External Sources"]
        S1["AWS Bedrock"]
        S2["LLM Gateway"]
        S3["OpenAI / Codex"]
        S4["Anthropic"]
        S5["Cursor"]
        S6["CSV Invoices"]
    end

    subgraph Ingestion["Ingestion Pipeline (Python)"]
        A["adapters/\npull + parse per source"]
        N["normalization.py\nraw usage → common token fields"]
        P["pricing.py\ntokens → $ (cache + tool-use + reasoning)"]
        AT["attribution.py\nresolve pillar / customer / employee"]
        PL["pipeline.py\npull → parse → price → attribute → upsert"]
    end

    subgraph Store["Store (Postgres + Object Store)"]
        CE["cost_events\n(range-partitioned fact table)"]
        DR["daily_rollups\n(materialized view)"]
        OBJ["Object Store\n(S3-compatible raw_ref archive)"]
    end

    subgraph API["Read API (FastAPI)"]
        EP["endpoints:\n/summary · /timeseries\n/breakdown · /drill\n/debug/entity · /leaderboard"]
    end

    subgraph Web["Web Dashboard (Next.js)"]
        UI["Dashboard · Pillars\nDebug · Leaderboard"]
    end

    Sources -->|"raw payloads"| A
    A -->|"raw record"| OBJ
    A -->|"raw dict"| N
    N -->|"token fields"| P
    P -->|"cost breakdown"| AT
    AT -->|"attributed CostEvent"| PL
    PL -->|"upsert on event_id+event_time"| CE
    CE -->|"refresh CONCURRENTLY"| DR
    DR -->|"aggregation queries"| EP
    CE -->|"per-call metrics"| EP
    EP -->|"JSON responses"| UI

    style EP stroke:#f90,stroke-width:3px
    style UI stroke:#f90,stroke-width:3px
```

---

## Code Map

```mermaid
graph LR
    subgraph ingestion["ingestion/ (Python package)"]
        schemas["schemas.py\nCostEvent · Pillar · Grain"]
        normalization["normalization.py\nnormalize_usage()"]
        pricing["pricing.py\ncalculate_cost_breakdown()"]
        attribution["attribution.py\nresolve()"]
        pipeline["pipeline.py\nshared stages"]
        http["http.py\nretry/backoff harness"]
        scheduler["scheduler.py\nAPScheduler + ingestion_runs"]
        adapters["adapters/\nbase · csv_invoice\nllm_gateway · openai\nanthropic · cursor · bedrock"]
        persistence["persistence/\nmodels · repository · migrations"]
    end

    subgraph api["api/ (FastAPI)"]
        apimain["main.py"]
        routes["routes/"]
        queries["queries.py"]
        apischemas["schemas.py"]
    end

    subgraph web["web/ (Next.js)"]
        app["app/\n(App Router pages)"]
        components["components/\nStackedBarChart · StatCard\nRankedList · Sparkline"]
        lib["lib/\nAPI client + TanStack Query hooks"]
    end

    DB[("Postgres\ncost_events\ndaily_rollups")]
    OBJ[("Object Store\nraw payload archive")]

    schemas --> pipeline
    normalization --> pipeline
    pricing --> pipeline
    attribution --> pipeline
    http --> adapters
    adapters --> pipeline
    pipeline --> persistence
    persistence --> DB

    adapters -->|"raw_ref"| OBJ

    scheduler --> adapters

    queries --> DB
    apischemas --> routes
    queries --> routes
    routes --> apimain

    lib --> app
    lib --> components
    app --> components

    apimain -->|"JSON / CSV"| lib

    style apimain stroke:#f90,stroke-width:3px
    style lib stroke:#f90,stroke-width:3px
```

### `ingestion/schemas.py`

The root of the data model. Defines `CostEvent` (Pydantic v2), `Pillar` (product / operational / corporate), and `Grain` (call / daily / invoice). `CostEvent` extends the `NormalizedResult` lineage from `llm-principles-benchmark` with attribution dimensions (`pillar`, `vendor`, `model_vendor`, `api`, `service`, `caller`, `customer_id`, `employee_id`, `attribution_status`), two new cost fields (`tool_use_cost`, `reasoning_cost`), and ingestion metadata (`source`, `raw_ref`, `ingested_at`, `is_estimated`).

**Architecture Invariant:** `schemas.py` has no I/O and no business logic. It is a pure data contract. Every other module imports it; it imports nothing from within the package. Violations here propagate to every layer.

**Architecture Invariant:** `non_cached_prompt_tokens` is always derived (`prompt_tokens − cached_prompt_tokens`) and is never stored separately as a source-supplied value. Tests assert it is never negative.

### `ingestion/normalization.py`

Reused from `llm-principles-benchmark`. The `normalize_usage(raw, model_vendor)` function maps a raw vendor API response to the token fields on `CostEvent`. It handles the per-provider quirks: OpenAI's nested usage structure and reasoning token layout, Anthropic's `input_tokens` and cache fields, Bedrock's CloudWatch token format.

**Architecture Invariant:** `normalization.py` is source-agnostic above the per-provider branch. It accepts a `model_vendor` enum and a raw dict; it does not know which adapter produced the dict. Adding a new vendor means adding one branch here — not a new module.

**Architecture Invariant:** `normalization.py` documents, per provider, whether that provider's output token count already includes reasoning tokens. This is the double-count guard referenced in `pricing.py`. If the contract changes for a provider, the normalization comment is the first thing to update and the per-provider test is the first thing to break.

### `ingestion/pricing.py`

Reused and extended from `llm-principles-benchmark`. `calculate_cost_breakdown()` accepts token counts and a model identifier, looks up rates in `model_catalog` (Postgres), and returns a typed `CostBreakdown` with per-component costs: `input_cost`, `cached_cost`, `output_cost`, `reasoning_cost`, `tool_use_cost`, and `total_cost_usd`.

Two benchmark gaps are closed here:

1. `tool_use_cost` — priced from a `tool_use_per_mtok` rate in `model_catalog`. This directly addresses the unattributable-spend problem described in the journal article: tool-use tokens were billed by vendors but not surfaced in cost accounting.
2. `reasoning_cost` — the `reasoning_tokens` parameter that existed but was unused in the benchmark is now wired up.

**Architecture Invariant:** Pricing is always bypassed — not approximated — when a vendor-supplied cost is already present (`invoice` grain, or `daily` grain with vendor cost). In that case `is_estimated=False` and the vendor figure is authoritative. `is_estimated=True` means exclusively "a model-family prefix fallback was used instead of an exact `model_catalog` match." It never means "we made something up."

**Architecture Invariant:** `pricing.py` never reads from the database directly. `model_catalog` rates are injected as a dict at call time by the pipeline layer. Pricing is a pure function: same inputs, same outputs, always.

### `ingestion/attribution.py`

New module. `resolve(event, services_table, customers_table, employees_table)` applies a deterministic resolution chain: gateway/source-supplied dimensions first, then the `services` table (`caller → service → pillar`), then `customers`/`employees` lookups. The output is a set of resolved dimension fields plus an `attribution_status`:

- `attributed` — customer or employee, service, and pillar all resolved.
- `partial` — some dimensions resolved; others missing (e.g., usage without a customer ID).
- `unattributed` — neither customer nor employee resolvable from any source.

**Architecture Invariant:** Attribution never re-prices. It reads and writes only the attribution dimension fields on `CostEvent`. The cost breakdown is immutable after `pricing.py` runs.

**Architecture Invariant:** Resolution is table-driven and pure. If mapping rules change, a backfill job re-resolves affected events by running `resolve()` again on persisted events, updating only dimension columns. The backfill is idempotent: running it twice is a no-op.

### `ingestion/pipeline.py`

The shared coordinator. Runs `parse → price → attribute → upsert` on every event produced by any adapter. `price` and `attribute` are applied unconditionally at this layer — adapters never call them directly. This keeps all vendor-specific code at the edges and the cost-event invariants central.

**Architecture Invariant:** `pipeline.py` is the only module that calls both `pricing.py` and `attribution.py`. Adapters only implement `pull` and `parse`. An adapter that tries to set cost or attribution fields directly is bypassing the shared stage and will produce inconsistent data.

### `ingestion/adapters/`

One module per source. Each implements the `IngestionAdapter` protocol: `source` (str), `grain` (Grain), `async pull(since, until) → AsyncIterator[dict]`, `parse(raw) → Iterable[CostEvent]`. The `pull` method archives every raw payload to the object store and records `raw_ref` before returning. The `parse` method fills only what the source natively provides; `pricing.py` and `attribution.py` fill the rest.

Sources in build order:

| Adapter | Grain | Key constraint |
|---|---|---|
| `csv_invoice` | invoice | Column mapping via per-vendor YAML; vendor cost is authoritative — pricing is bypassed |
| `llm_gateway` | call | Captures `customer_id`, `caller`, and tool-use costs — the richest attribution source |
| `openai` | call/daily | Reuses OpenAI normalization branch; reasoning tokens handling per FR-4 |
| `anthropic` | call/daily | Thinking-token handling; cache field mapping |
| `cursor` | daily | Employee-level → Corporate AI pillar |
| `bedrock` | call | Three-way reconciliation (Bedrock cost + invocation logs + CloudWatch) on request ID / time window |

**Architecture Invariant:** Every adapter archives raw payloads to the object store before parsing. If `raw_ref` is null on a `CostEvent`, that event has no audit trail — this is a data integrity violation, not a graceful degradation.

**Architecture Invariant:** The Bedrock adapter is the only adapter that performs multi-source joins. All other adapters have a single upstream payload shape. Bedrock's reconciliation complexity is contained entirely within `adapters/bedrock.py`. Unmatched records from a partial Bedrock join load as `attribution_status="partial"`, never dropped.

### `ingestion/http.py`

Reused from `providers.py` in `llm-principles-benchmark`. Provides `post_json()` with exponential-backoff retry. Adapters call this; they do not implement their own HTTP retry logic.

**Architecture Invariant:** All outbound HTTP for ingestion goes through `http.py`. An adapter that uses `httpx` directly bypasses the retry harness and will fail inconsistently under rate limits.

### `ingestion/scheduler.py`

APScheduler wrapper. Runs each adapter on a per-source cadence, records every run in an `ingestion_runs` table (source, window, rows_ingested, status, error_message), and degrades gracefully: a dead source emits a warning and does not abort other sources' runs.

**Architecture Invariant:** The scheduler writes `ingestion_runs` for every run, including failures. The Debug screen's data-quality view reads this table. If runs go unrecorded, the health view silently goes dark — a worse failure mode than a visible error.

### `ingestion/persistence/`

Three submodules: `models.py` (SQLAlchemy 2.0 async ORM mapping for `cost_events` and dimension tables), `repository.py` (the upsert and query primitives the pipeline and read API use), `migrations/` (Alembic versioned schema history).

The upsert key is `(event_id, event_time)`. The partition key (`event_time`) must be part of the PK because Postgres requires the partition column in any unique constraint on a partitioned table.

**Architecture Invariant:** Foreign keys between `cost_events` and the dimension tables (`customers`, `employees`, `services`, `model_catalog`) are deliberately **not** enforced in the database. Dirty ingestion — a source record referencing a customer ID that does not yet exist in the `customers` table — must never block a write. Referential integrity is enforced by the application layer and surfaced as attribution quality, not as a write failure.

**Architecture Invariant:** `repository.py` is the only module that writes to `cost_events`. The read API's `queries.py` reads but does not write. If a module outside `repository.py` constructs a raw SQL `INSERT` into `cost_events`, idempotency guarantees break.

### `api/`

This is an **API Boundary**. Code above this line (the Next.js dashboard, any future consumer) talks to the public read API. Code below implements storage and ingestion without exposure. The API surface is intentionally read-only: no ingestion endpoints, no admin endpoints, no direct table access.

`main.py` assembles the FastAPI app. `routes/` registers the endpoints. `queries.py` contains all SQL (via SQLAlchemy). `schemas.py` defines the Pydantic response models — these are the stable contract that the web app's TypeScript client types are checked against.

All endpoints share `from`, `to`, `granularity` (daily/weekly/monthly), and optional dimension filters. Reads go to `daily_rollups` unless per-call precision is needed (cache-hit rate, avg cost/call), which forces the fact table.

Endpoint surface:

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/summary` | Stat cards: total spend, today in-progress, top source |
| `GET /api/v1/timeseries` | Stacked time-series by any dimension |
| `GET /api/v1/breakdown` | Ranked entities with sparkline and $/call |
| `GET /api/v1/drill` | One hierarchy level for any dimension path |
| `GET /api/v1/debug/entity` | Per-caller/model totals, token breakdown, org comparison |
| `GET /api/v1/leaderboard` | Employees ranked by spend / tokens / calls |
| `GET /api/v1/breakdown.csv` | Streaming CSV export of any breakdown |

**Architecture Invariant:** The read API never touches the object store. Raw payloads are ingestion-time artifacts. The API serves only derived, attributed, priced data from Postgres.

### `api/queries.py`

All aggregation SQL lives here. This is an adaptation of `charts.py` logic from `llm-principles-benchmark`, extended to serve the full dimension-path drill model. Tests assert query plans hit `daily_rollups` for standard requests (not the fact table).

**Architecture Invariant:** Query logic is not in route handlers. Routes validate inputs and serialize outputs; `queries.py` owns all database interaction. This boundary exists so contract tests can exercise the query layer independently of the HTTP layer.

### `web/`

This is an **API Boundary**. The dashboard is a pure consumer of the FastAPI read API. It has no direct database access, no ingestion logic, and no knowledge of vendor-specific data shapes.

`app/` contains the Next.js App Router page components: Dashboard, PillarPage, CustomersPage, DebugPage, LeaderboardPage. `components/` holds the reusable primitives: `StackedBarChart`, `StatCard`, `RankedList`, `Sparkline`, `ComparisonBar`, `DimensionTabs`. `lib/` holds the typed API client and TanStack Query hooks (`useTimeseries`, `useBreakdown`, `useDebugEntity`) that all components use.

Server Components fetch initial data. Client components handle interactivity (tab switches, filter pills, time-range changes). The time range is global state that drives all queries.

**Architecture Invariant:** TypeScript types for all API responses are generated from or checked against `api/schemas.py`. The contract cannot silently drift: if `api/schemas.py` changes an endpoint shape, the TypeScript client will fail to compile before the mismatch reaches production.

**Architecture Invariant:** `$/call` is conditionally rendered — hidden when the entity's events are entirely `invoice` or `daily` grain, where per-call cost is not meaningful. This graceful degradation is enforced in the `RankedList` component and tested explicitly.

---

## Cross-Cutting Concerns

### Testing Strategy

Testing follows TDD (spec constitution Article IV: "a failing test precedes implementation"). The suite extends the existing `pytest + hypothesis` tests from `llm-principles-benchmark` rather than replacing them.

**Unit tests** (fast, no I/O): `normalization.py` and `pricing.py` are tested with golden fixtures — a captured raw vendor payload goes in, the expected `CostEvent` token fields and cost breakdown come out. One golden test per provider, per pricing scenario (exact match, prefix fallback, double-count guard). Hypothesis property tests cover the `calculate_cost_breakdown` invariant: `total_cost_usd == sum(component costs)` for any valid input.

**Integration tests** (real Postgres): `repository.py` is tested against a real Postgres instance (Docker in CI). Key assertions: the same 1,000-event batch upserted twice leaves exactly 1,000 rows; `REFRESH MATERIALIZED VIEW CONCURRENTLY daily_rollups` completes successfully after load.

**Contract tests** (seeded database): Every API endpoint is tested against a seeded dataset with known figures. These tests assert both the response shape (Pydantic model validates) and the numbers (the seeded data is deterministic so expected values are exact). A contract test failure means either the query changed or the schema drifted.

**End-to-end tests** (Playwright): Dashboard interactions — load with seed data, tab switches, filter pills, time-range changes, Export CSV download. The Debug screen Playwright test searches "Signal Engine" and asserts that the token breakdown includes a Tool Use row and the org-comparison bars render. These are the acceptance criteria for specs 0005, 0006, and 0007.

Representative unit test shape:

```python
def test_llm_gateway_tool_use_pricing():
    raw = load_fixture("llm_gateway_tool_use_call.json")
    event = normalize_usage(raw, model_vendor="Anthropic")
    assert event.tool_use_tokens == 2500
    breakdown = calculate_cost_breakdown(
        "claude-3-5-sonnet",
        prompt_tokens=event.prompt_tokens,
        completion_tokens=event.completion_tokens,
        tool_use_tokens=event.tool_use_tokens,
    )
    assert breakdown["tool_use_cost"] > 0
    assert breakdown["total_cost_usd"] == pytest.approx(
        breakdown["input_cost"] + breakdown["output_cost"] + breakdown["tool_use_cost"]
    )
```

Coverage floor: 70% (inherited from `llm-principles-benchmark`). `ruff` and `mypy` (Python), `tsc --strict` (web), run on every PR.

### Error Handling

The system distinguishes between two failure modes: **pipeline degradation** (one source fails; others continue) and **data integrity violations** (fabricated numbers, silent data loss — never acceptable).

In the ingestion pipeline, a single adapter failure is caught at the scheduler level, written to `ingestion_runs` with `status="error"` and the exception message, and treated as a warning. Other scheduled adapters for that run continue. This is the "dead provider degrades, doesn't abort" guarantee from spec 0003 FR-6.

At the pipeline stage level, a parsing failure on a single raw record is logged with the `raw_ref` (the object store key lets you retrieve the exact payload that failed). The run continues with other records. A record that cannot be parsed is not silently skipped — it increments an error counter in `ingestion_runs`.

`is_estimated=False` is not a fallback value — it means the vendor cost was authoritative. `is_estimated=True` means pricing used a model-family prefix match. There is no third state that means "we weren't sure." If a model cannot be priced at all, the event is rejected with a logged error, not silently written with a zero cost.

In the API layer, FastAPI validation rejects bad query parameters (`granularity`, `dimension`) with `422 Unprocessable Entity` and a typed error message. Server errors return `500` with a logged traceback. The API never returns partial results that look like complete results — empty ranges return empty arrays, not omitted keys.

### Observability

Structured (JSON) logs with correlation IDs flow across the ingestion run and across a single HTTP request chain. An ingestion run ID links scheduler → adapter → pipeline → repository log lines for a single pull window.

The `ingestion_runs` table is the primary health signal: source, window, rows ingested, status, and error message. The Debug screen exposes a data-quality view over this table — unattributed spend by source, runs with errors, and the share of events missing tool-use cost. You know the pipeline is unhealthy by looking at the dashboard, not by tailing logs.

The read API exposes a Prometheus-style metrics endpoint (spec 0009) with four signals: ingestion lag (now minus the most recent `ingestion_runs.finished_at`), rows per run, error rate, and read-API p95 latency.

### Configuration

Runtime configuration splits into two kinds: **secrets** (vendor API keys, DB credentials, object store credentials) and **operational config** (adapter cadences, alert thresholds, attribution mapping rules).

Secrets live in environment variables (`.env` locally, a secret manager in production). They are never committed. `.env.example` documents every required key. CI scans for committed secrets.

Operational config (adapter cadences, per-vendor column mappings for CSV invoices) lives in YAML files in the repo. Attribution mapping rules live in the `services` table in Postgres — they are data, not code, so changing them does not require a deploy.

`model_catalog` (pricing rates per model) is also a database table, not a hardcoded dict. Adding a model or updating a price is a row insert or update, not a code change.

**Architecture Invariant:** The boundary between "config that requires a deploy" and "config that is data" is deliberate. Attribution rules, pricing rates, and column mappings are all data. Adapter source URLs, credential references, and retry parameters are code config (env vars or YAML). Nothing that a non-engineer legitimately needs to change should require a deploy.

### Cancellation and Lifecycle

Ingestion adapters use `httpx` async with per-request timeouts. A hung vendor call times out rather than blocking the scheduler slot indefinitely. APScheduler will not overlap concurrent runs of the same adapter: if the previous run is still in progress when the next cron fires, it is skipped and logged.

The `daily_rollups` materialized view is refreshed `CONCURRENTLY` — it does not take an exclusive lock. Dashboard queries continue to serve the previous snapshot during the refresh. This is a deliberate trade: slightly stale aggregates are acceptable; blocking dashboard reads during ingestion is not.

Monthly Postgres partitions for `cost_events` must exist before the month begins. A scheduled maintenance job (spec 0008 FR-7) creates the next month's partition in advance. If the partition is missing when ingestion tries to write, the write fails with a Postgres error. The maintenance job runs on a schedule and is tested against a mocked clock.

---

## Architecture Invariants (Summary)

The constitution (`specs/constitution.md`) is the authoritative invariant set. The invariants below are the architectural constraints most likely to be violated accidentally by contributors; they are stated here as reminders, not as substitutes for the spec.

1. **One cost-event model.** Everything collapses to `CostEvent`. No per-source special-casing above the ingestion edge. A route handler that branches on `source` is a violation.

2. **Trustworthy by construction.** Every figure traces to a `raw_ref` (object store key) and a pricing basis (`is_estimated`). No event is written with fabricated cost, ever.

3. **Attribution is first-class — its absence is visible.** `attribution_status` is non-nullable. Unattributed spend appears as a distinct row in every aggregation surface, never silently omitted. The Leaderboard's "Unattributed" row (spec 0007 FR-4) is an explicit requirement, not an edge case.

4. **Graceful degradation by grain.** `invoice`-grain events carry no token fields (null is valid). Per-call metrics (`$/call`, cache-hit rate) degrade gracefully to hidden/null for invoice and daily-grain entities. Dollar totals always work.

5. **Idempotent ingestion.** Re-running any adapter over any window adds zero rows if the events were already ingested. The `(event_id, event_time)` upsert key is the enforcement mechanism; `event_id` derivation must be deterministic across runs.

6. **No layer reaches around another.** Ingestion writes to Postgres; the read API reads from Postgres; the web app reads from the API. The web app does not talk to Postgres. Ingestion does not serve HTTP. The API does not call vendor APIs.

7. **Reuse the proven core.** `normalization.py` and `pricing.py` are extended, not rewritten. Their existing pytest + hypothesis suite is the regression floor. A rewrite is a spec-level decision, not a contributor-level one.
