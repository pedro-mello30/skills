# Architecture

This document describes the architecture of a TypeScript CLI tool that reads YAML
configuration files, fans out prompts to multiple LLM providers (OpenAI, Anthropic,
Gemini) in parallel, streams the responses, deduplicates requests via an in-process
cache, and writes structured results to JSON output files.

Start with the [Bird's Eye View](#birds-eye-view) if this is your first read. The
entry point is [`src/cli.ts`](src/cli.ts).

---

## Bird's Eye View

The tool is a _batch prompt runner_. A caller describes what they want — which
providers to call, which prompts to run, output paths — in a YAML config file.
The CLI reads that config, fans the prompt(s) out to all configured providers
simultaneously, streams each provider's response through a parser, and writes a
single structured JSON file per run.

**Ground state** (what the system must receive to do anything): a valid YAML config
file and at least one configured provider API key. Everything else — parallel
execution, streaming assembly, cache lookups, output formatting — is derived
behavior the engine produces from those inputs.

**Consumer relationship**: the caller is a human or CI script. They do not call
library APIs; they invoke a binary. The only public interface is the CLI flags and
the YAML config schema. The internals are not designed to be imported.

```mermaid
graph TD
    User["User / Shell"]
    Config["YAML Config Files"]
    CLI["src/cli.ts\nEntry Point"]
    Engine["src/engine/\nOrchestrator"]
    Cache["src/cache/\nDedup Cache"]
    Providers["src/providers/\nOpenAI · Anthropic · Gemini"]
    Parsers["src/parsers/\nResponse Parsing"]
    Formatters["src/formatters/\nOutput Formatting"]
    Output["JSON Output Files"]

    User -->|"CLI args + flags"| CLI
    Config -->|"loaded on startup"| CLI
    CLI -->|"validated config"| Engine
    Engine -->|"check for cached result"| Cache
    Cache -->|"cache hit: return stored"| Engine
    Engine -->|"parallel fan-out"| Providers
    Providers -->|"streamed token chunks"| Parsers
    Parsers -->|"structured LLMResponse"| Engine
    Engine -->|"aggregated responses"| Formatters
    Formatters -->|"formatted JSON"| Output
    Engine -->|"store result"| Cache
```

---

## Code Map

### `src/cli.ts`

The entry point and **API Boundary**. `cli.ts` owns argument parsing, YAML config
loading, schema validation, and process exit codes. It translates the outside world
(argv, env vars, files on disk) into a single `RunConfig` value and hands it to the
engine. It also owns the top-level `try/catch` that turns thrown errors into
non-zero exits.

**This is an API Boundary.** Everything the outside world can observe — flag names,
env var names, the YAML schema, exit codes, stdout/stderr format — is defined here.
Nothing below `cli.ts` should read `process.argv` or call `process.exit`.

**Architecture Invariant:** `cli.ts` never contains business logic. If you find
provider selection, caching decisions, or response assembly inside `cli.ts`, that
logic belongs in `src/engine/`.

**Architecture Invariant:** Config validation is _complete_ before the engine is
called. The engine may assume every field in `RunConfig` is present and type-safe;
it never re-validates.

---

### `src/engine/`

The orchestration core. The engine receives a `RunConfig`, resolves which providers
to call, checks the cache, fans requests out in parallel using `Promise.all` / async
iterators, collects parsed responses, and passes the aggregated result to the
formatter. It owns the concurrency model and the retry/timeout policy.

**Architecture Invariant:** The engine has no knowledge of any specific provider's
wire protocol. It dispatches through the `Provider` interface (`stream(request):
AsyncIterable<Chunk>`). Adding a new provider requires touching `src/providers/`
and registering it — not modifying the engine.

**Architecture Invariant:** The engine does not read from disk and does not write
to disk. All I/O (config loading, output writing) lives at the CLI and formatter
layers respectively.

**Architecture Invariant:** Parallelism is expressed as `Promise.all` over provider
calls that return async iterables. The engine does not use worker threads or child
processes. Concurrency is I/O-bound, not CPU-bound.

---

### `src/providers/`

One file per LLM provider (`openai.ts`, `anthropic.ts`, `gemini.ts`), each
implementing the shared `Provider` interface. A provider translates a
`ProviderRequest` (model name, prompt, options) into the provider's API call and
yields raw streaming chunks. Each provider owns authentication, endpoint selection,
and SDK-specific retry behavior.

**Architecture Invariant:** Providers are _leaf nodes_. They import from no other
`src/` module — not from the engine, not from parsers. A provider's only job is to
yield raw bytes/objects from the network. Parsing those chunks into a
`LLMResponse` is the parser's job.

**Architecture Invariant:** A provider never accumulates a full response in memory
before yielding. Every provider must yield chunks incrementally. This is the
contract that makes streaming composition possible at the engine layer.

**Architecture Invariant:** Provider credentials come in through the `ProviderRequest`
(injected by the engine from `RunConfig`). Providers never read `process.env`
directly.

---

### `src/parsers/`

Stateless functions that consume an `AsyncIterable<RawChunk>` (from a provider) and
produce a `LLMResponse`. Each provider may need its own parser because streaming
event shapes differ across APIs (Server-Sent Events, newline-delimited JSON,
delta objects). The parser assembles the full text, extracts usage metadata (tokens,
finish reason, model name), and surfaces structured errors.

**Architecture Invariant:** Parsers are _pure functions over async streams_. They
hold no connection state, no timers, and no references to the network. Given the
same sequence of chunks, they must always produce the same `LLMResponse`. This
makes them trivially unit-testable with fixture chunk arrays.

**Architecture Invariant:** A parser must not swallow or silently discard error
chunks. If a provider sends an error event mid-stream, the parser must surface it
as a rejected promise or an `LLMResponse` with `status: "error"`. Silent truncation
is a correctness bug.

---

### `src/cache/`

An in-process request deduplication cache. The cache stores `LLMResponse` values
keyed on a deterministic hash of `(provider, model, prompt, relevant options)`. On
a cache hit the engine skips the network call entirely. The cache is consulted
before the parallel fan-out and populated after all responses are parsed.

**Architecture Invariant:** The cache key must be derived _only_ from inputs that
affect the response. Temperature, top-p, and other sampling parameters must be
included. Provider API version must be included. Do not cache across model versions
silently.

**Architecture Invariant:** The cache is ephemeral within a process by default. It
does not persist to disk unless an explicit `--cache-dir` is configured. Code that
assumes the cache survives between CLI invocations is incorrect.

**Architecture Invariant:** Cache reads and writes must never throw. A cache failure
(e.g., storage full, serialization error) must be logged as a warning and then the
request must proceed as if the cache were empty. The cache is an optimization, not
a correctness dependency.

---

### `src/formatters/`

Takes `LLMResponse[]` (one per provider) and writes a structured JSON file at the
configured output path. The formatter owns the output schema — field names, nesting,
metadata fields (timestamps, model names, token counts). It never initiates network
requests or reads from the cache.

**Architecture Invariant:** The formatter must not mutate or re-rank responses.
Response order in the output file reflects the order providers are listed in the
config, not arrival order. Deterministic output order makes diffing runs reliable.

**Architecture Invariant:** The formatter is the _only_ place that writes to disk.
All other modules pass data in memory. If you need to add a side-channel output
(e.g., CSV export, summary file), add a new formatter — do not add `fs.writeFile`
calls elsewhere.

---

### Module Dependency Map

```mermaid
graph LR
    subgraph Boundary ["API Boundary"]
        CLI["src/cli.ts"]
    end

    subgraph Core ["Core Modules"]
        Engine["src/engine/"]
        Cache["src/cache/"]
        Parsers["src/parsers/"]
        Formatters["src/formatters/"]
    end

    subgraph Leaves ["Provider Adapters"]
        Providers["src/providers/"]
        OpenAI["providers/openai.ts"]
        Anthropic["providers/anthropic.ts"]
        Gemini["providers/gemini.ts"]
    end

    CLI -->|"RunConfig"| Engine
    Engine -->|"CacheKey"| Cache
    Engine -->|"ProviderRequest"| Providers
    Providers --> OpenAI
    Providers --> Anthropic
    Providers --> Gemini
    OpenAI -->|"AsyncStream"| Parsers
    Anthropic -->|"AsyncStream"| Parsers
    Gemini -->|"AsyncStream"| Parsers
    Parsers -->|"LLMResponse"| Engine
    Engine -->|"LLMResponse[]"| Formatters
    Formatters -->|"writes JSON"| Output["fs / JSON files"]

    style CLI stroke:#f90,stroke-width:3px
```

---

## Sequence Diagram — Single Request Lifecycle

A single `llm-cli run` invocation, showing cache miss and parallel provider
fan-out:

```mermaid
sequenceDiagram
    actor User
    participant CLI as src/cli.ts
    participant Engine as src/engine/
    participant Cache as src/cache/
    participant OAI as providers/openai.ts
    participant ANT as providers/anthropic.ts
    participant GEM as providers/gemini.ts
    participant Parser as src/parsers/
    participant Fmt as src/formatters/

    User->>CLI: llm-cli run --config config.yaml
    CLI->>CLI: load + validate YAML config
    CLI->>Engine: execute(RunConfig)
    Engine->>Cache: lookup(cacheKey)
    Cache-->>Engine: miss

    par Fan-out to all providers
        Engine->>OAI: stream(prompt, opts)
        Engine->>ANT: stream(prompt, opts)
        Engine->>GEM: stream(prompt, opts)
    end

    OAI-->>Parser: token stream
    ANT-->>Parser: token stream
    GEM-->>Parser: token stream

    Parser-->>Engine: LLMResponse (openai)
    Parser-->>Engine: LLMResponse (anthropic)
    Parser-->>Engine: LLMResponse (gemini)

    Engine->>Cache: store(cacheKey, responses)
    Engine->>Fmt: format(responses[])
    Fmt->>Fmt: write output.json
    Fmt-->>CLI: done
    CLI-->>User: exit 0
```

On a **cache hit**, the `lookup` call returns the stored `LLMResponse[]` directly
and the entire provider/parser path is skipped. The formatter still runs because
output path or format may differ between invocations.

---

## Architecture Invariants — Summary

These invariants hold across the entire codebase. Any change that violates one
requires deliberate discussion, not a quiet workaround:

1. **Disk I/O is bounded to two modules.** Only `cli.ts` reads from disk (config).
   Only `src/formatters/` writes to disk (output). All other data flows in memory.

2. **No module below `cli.ts` reads `process.argv` or `process.env`.** Environment
   is injected through `RunConfig`; it is not pulled from globals.

3. **Providers are leaf nodes.** The import graph is a DAG rooted at `cli.ts`.
   Providers do not import from engine, parsers, cache, or formatters.

4. **The public contract is the CLI flags + YAML schema.** Nothing in `src/engine/`
   or below is intended to be imported as a library. Internal types are not semver
   stable.

5. **Streaming is end-to-end.** A response is never fully buffered before the next
   stage can begin processing. The chain `provider → parser → engine` uses async
   iterables throughout.

---

## Cross-Cutting Concerns

### Testing Strategy

The layered architecture intentionally creates cheap test boundaries:

- **Parsers** are the most heavily unit-tested module. A parser test is a pure
  function call: provide a fixture array of raw chunks, assert on the returned
  `LLMResponse`. No network, no process, no state. Tests run in milliseconds.

- **Providers** are tested with recorded HTTP fixtures (e.g., nock or msw). The
  goal is to verify that the SDK calls are formed correctly and that the async
  iterator contract is met, not to test the remote API.

- **Engine** tests use mock providers (objects implementing the `Provider` interface
  that return fixture streams). This lets concurrency and caching logic be tested
  without any network calls.

- **Integration tests** (end-to-end) call real provider APIs in CI using test API
  keys. These are gated behind an environment variable (`INTEGRATION=true`) and
  run separately from the unit suite.

A representative unit test for a parser looks like:

```typescript
import { parseOpenAIStream } from '../src/parsers/openai';
import { openaiFixtureChunks } from './fixtures/openai-stream';

test('assembles full text from delta chunks', async () => {
  const response = await parseOpenAIStream(openaiFixtureChunks());
  expect(response.text).toBe('Hello, world!');
  expect(response.usage.totalTokens).toBe(42);
  expect(response.status).toBe('success');
});
```

### Error Handling

The system uses TypeScript's type system plus explicit `Result`-style return values
for expected failure cases (provider error, cache miss, parse failure). Unexpected
failures are allowed to throw and bubble to the top-level handler in `cli.ts`.

- **Provider errors** (rate limit, auth failure, network timeout) are caught inside
  the provider and surfaced as a rejected promise with a typed `ProviderError`. The
  engine decides whether to retry, skip, or abort the run based on `RunConfig`.

- **Parse errors** (malformed stream, missing required fields) cause the parser to
  return an `LLMResponse` with `status: "error"` and a `parseError` field. The run
  does not abort; the formatter writes the error response alongside successful ones.

- **Config validation errors** are always fatal. A bad config exits immediately with
  a human-readable message and exit code 1.

- **Cache errors** are non-fatal (see Architecture Invariant above). They are
  logged at `warn` level and the request proceeds.

The system does not use `(T, Vec<Error>)` accumulation. Errors are surfaced at the
layer that detects them and handled one level up. There is no global error bus.

### Observability

Structured logging is the primary observability mechanism. The logger is initialized
in `cli.ts` and passed down via `RunConfig` — no module calls a global logger
directly. Log output goes to stderr; response output goes to stdout (or a file).

Log levels map to verbosity flags:

| Flag | Level | What you see |
|------|-------|-------------|
| (default) | `warn` | Fatal errors and cache warnings |
| `--verbose` | `info` | Per-provider request start/end, cache hits |
| `--debug` | `debug` | Raw chunk traces, timing breakdown |

Token usage and latency per provider are always included in the JSON output
regardless of log level — they are data, not log noise.

### Cancellation and Lifecycle

The engine propagates an `AbortSignal` to every provider call. When the signal
fires (user Ctrl-C, timeout reached), each provider's streaming request is aborted
at the HTTP level via the SDK's signal support. Partially assembled responses are
discarded; the formatter is not called on a cancelled run.

The process exits with code 130 on SIGINT (matching shell convention) and code 1
on timeout.

**Architecture Invariant:** All long-running async operations accept an
`AbortSignal` parameter. A module that ignores cancellation is a bug.

### Configuration

Runtime configuration is expressed exclusively in YAML files. The schema is
validated against a TypeScript interface (`RunConfig`) at startup using a library
such as `zod`. There is no runtime configuration read after the initial load — the
system is stateless with respect to configuration changes during a run.

The boundary between config and code: if a value can reasonably differ between
two users running the same binary, it belongs in the YAML config. If it is a
structural decision about how the system works, it belongs in code.

Environment variables (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) are
the exception: they are the standard credential injection mechanism and are read by
`cli.ts` during startup and folded into `RunConfig`. Once folded in, the rest of
the system sees only `RunConfig`.
