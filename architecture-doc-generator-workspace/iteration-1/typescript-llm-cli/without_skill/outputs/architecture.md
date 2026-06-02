# Architecture: TypeScript LLM CLI

## Table of Contents

1. [Overview](#overview)
2. [High-Level Architecture](#high-level-architecture)
3. [Module Breakdown](#module-breakdown)
   - [Entry Point: src/cli.ts](#entry-point-srccilts)
   - [Providers: src/providers/](#providers-srcproviders)
   - [Engine: src/engine/](#engine-srcengine)
   - [Parsers: src/parsers/](#parsers-srcparsers)
   - [Formatters: src/formatters/](#formatters-srcformatters)
   - [Cache: src/cache/](#cache-srccache)
4. [Data Flow](#data-flow)
5. [Sequence Diagram: Single Request Flow](#sequence-diagram-single-request-flow)
6. [Sequence Diagram: Parallel Multi-Provider Request Flow](#sequence-diagram-parallel-multi-provider-request-flow)
7. [Configuration Schema](#configuration-schema)
8. [Output Schema](#output-schema)
9. [Architecture Invariants](#architecture-invariants)
10. [Error Handling Strategy](#error-handling-strategy)
11. [Concurrency Model](#concurrency-model)
12. [Extension Points](#extension-points)
13. [Dependency Map](#dependency-map)

---

## Overview

This tool is a TypeScript CLI that reads YAML configuration files, dispatches prompts to multiple LLM providers (OpenAI, Anthropic, Gemini) in parallel, streams responses, deduplicates requests through a caching layer, and writes structured output to JSON files.

The design prioritises:

- **Provider isolation** — each provider is encapsulated behind a uniform interface; adding a new provider requires no changes outside `src/providers/`.
- **Parallel execution** — requests to different providers are dispatched concurrently; the engine aggregates results without blocking on the slowest responder.
- **Streaming-first** — responses are consumed as streams from every provider, enabling incremental output and low time-to-first-token.
- **Deterministic output** — structured JSON output is reproducible given the same config and the same provider responses; the cache layer makes reruns cheap.

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                            src/cli.ts                               │
│  • Parses CLI arguments (flags, --config path)                      │
│  • Reads YAML config file → Config object                           │
│  • Instantiates Engine with resolved providers & options            │
│  • Writes final JSON output to disk                                 │
└────────────────────────────┬────────────────────────────────────────┘
                             │ Config
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                          src/engine/                                │
│  • Orchestrates parallel provider calls via Promise.allSettled      │
│  • Coordinates cache lookup before dispatching                      │
│  • Streams chunks to parsers in real time                           │
│  • Collects parsed results and passes to formatters                 │
└──────┬──────────────────┬──────────────────┬───────────────────────┘
       │                  │                  │
       ▼                  ▼                  ▼
┌────────────┐   ┌────────────────┐   ┌──────────────┐
│ src/cache/ │   │ src/providers/ │   │ src/parsers/ │
│            │   │                │   │              │
│ • SHA-256  │   │ • OpenAI       │   │ • Stream     │
│   keying   │   │ • Anthropic    │   │   assembler  │
│ • File-    │   │ • Gemini       │   │ • JSON/text  │
│   backed   │   │ • BaseProvider │   │   extractor  │
│   store    │   │   interface    │   │              │
└────────────┘   └────────────────┘   └──────┬───────┘
                                             │ ParsedResponse
                                             ▼
                              ┌──────────────────────────┐
                              │     src/formatters/       │
                              │  • JSON serialiser        │
                              │  • Output file writer     │
                              │  • Summary renderer       │
                              └──────────────────────────┘
```

---

## Module Breakdown

### Entry Point: `src/cli.ts`

**Responsibilities**

- Parse command-line arguments (e.g. `--config`, `--output`, `--dry-run`, `--verbose`).
- Load and validate the YAML config file using a schema validator (e.g. `zod` or `ajv`).
- Resolve environment variables for API keys referenced from the config.
- Construct the `Engine` with the resolved `Config` and a set of instantiated `Provider` objects.
- Invoke `engine.run()` and await the aggregated result.
- Delegate final output writing to the formatter, or exit with a non-zero code on failure.

**Key types**

```typescript
interface CliOptions {
  config: string;         // path to YAML config
  output?: string;        // path prefix for output JSON files
  dryRun: boolean;        // skip actual API calls; use cached data only
  verbose: boolean;       // stream progress to stderr
}
```

**Invariant**: `cli.ts` contains no business logic. All decision-making is delegated to `Engine`. The CLI layer is thin by design.

---

### Providers: `src/providers/`

**Responsibilities**

- Provide a uniform streaming interface over three distinct APIs.
- Translate provider-specific request/response formats to/from the internal `LLMRequest` / `StreamChunk` types.
- Surface provider errors as typed `ProviderError` instances so the engine can handle them uniformly.

**Interface contract**

```typescript
interface Provider {
  readonly name: 'openai' | 'anthropic' | 'gemini';

  /**
   * Returns an async iterable of stream chunks.
   * Callers must consume the entire iterable to ensure connection cleanup.
   */
  stream(request: LLMRequest): AsyncIterable<StreamChunk>;
}

interface LLMRequest {
  model: string;
  systemPrompt?: string;
  userPrompt: string;
  temperature?: number;
  maxTokens?: number;
}

interface StreamChunk {
  provider: string;
  delta: string;          // incremental text content
  finishReason?: string;  // 'stop' | 'length' | 'error' | null
  usage?: TokenUsage;
}
```

**Files**

| File | Purpose |
|---|---|
| `base.provider.ts` | Abstract base with retry logic, timeout wrapper, error normalisation |
| `openai.provider.ts` | OpenAI Chat Completions streaming via `openai` SDK |
| `anthropic.provider.ts` | Anthropic Messages streaming via `@anthropic-ai/sdk` |
| `gemini.provider.ts` | Gemini `generateContentStream` via `@google/generative-ai` SDK |
| `index.ts` | Factory function `createProviders(config)` → `Provider[]` |

**Invariant**: No provider module imports from `engine/`, `parsers/`, `formatters/`, or `cache/`. The dependency arrow is strictly one-way: `engine → providers`.

---

### Engine: `src/engine/`

**Responsibilities**

- Accept a `Config` and a list of `Provider` instances.
- For each `PromptTask` defined in the config, check the cache before dispatching.
- Dispatch all cache-miss tasks to their respective providers concurrently using `Promise.allSettled`.
- Pipe each provider's `AsyncIterable<StreamChunk>` through the parser in real time.
- Collect `ParsedResponse` objects and hand them to the formatter.
- Return a final `RunResult` to the CLI layer.

**Files**

| File | Purpose |
|---|---|
| `engine.ts` | `Engine` class — main orchestration loop |
| `task.ts` | `PromptTask` type, task resolution from config |
| `scheduler.ts` | Concurrency limiter (semaphore) to cap simultaneous open connections |
| `runner.ts` | Per-task execution: cache check → stream → parse |

**Key method**

```typescript
class Engine {
  async run(): Promise<RunResult>;
}

interface RunResult {
  tasks: TaskResult[];
  durationMs: number;
  cacheHits: number;
  cacheMisses: number;
}

interface TaskResult {
  taskId: string;
  provider: string;
  model: string;
  parsed: ParsedResponse;
  fromCache: boolean;
  durationMs: number;
}
```

**Invariant**: The engine never accesses the file system directly. File I/O is the responsibility of `cli.ts` (input) and `formatters/` (output). The engine treats `Cache` as an opaque key-value store — it does not know about cache file paths.

---

### Parsers: `src/parsers/`

**Responsibilities**

- Consume `AsyncIterable<StreamChunk>` and assemble a complete response.
- Extract structured content (e.g. a fenced JSON block, a plain-text answer, or a tool-call payload) from the assembled text.
- Return a `ParsedResponse` that is provider-agnostic.

**Files**

| File | Purpose |
|---|---|
| `stream-assembler.ts` | Accumulates `delta` strings from chunk stream into a full string |
| `json-extractor.ts` | Extracts first valid JSON object/array from a string using balanced-bracket scanning |
| `text-extractor.ts` | Identity extractor — returns raw assembled text as structured output |
| `parser-registry.ts` | Maps `outputFormat` config value to the correct extractor |
| `index.ts` | `parse(stream, format): Promise<ParsedResponse>` entry point |

```typescript
interface ParsedResponse {
  raw: string;                      // full assembled text
  structured: unknown;              // extracted payload (JSON or raw text)
  outputFormat: 'json' | 'text';
  parseError?: string;              // set if extraction failed; raw still preserved
}
```

**Invariant**: Parsers are pure functions of their input stream — they hold no state between tasks and have no side effects. A parser never writes to disk, calls a provider, or reads the cache.

---

### Formatters: `src/formatters/`

**Responsibilities**

- Accept an array of `TaskResult` objects from the engine.
- Serialise results to well-formed JSON.
- Write one output file per task (or a single aggregated file, per config) to the path specified by `CliOptions.output`.
- Optionally render a human-readable summary to `stdout`.

**Files**

| File | Purpose |
|---|---|
| `json-formatter.ts` | Serialises `TaskResult[]` to indented JSON |
| `file-writer.ts` | Atomic write via temp file + rename; respects `--output` prefix |
| `summary-renderer.ts` | Tabular or list summary printed to `stdout` after all writes complete |
| `index.ts` | `format(results, options): Promise<void>` entry point |

**Output file naming convention**

```
<output-prefix>/<taskId>-<provider>-<timestamp>.json
```

**Invariant**: Formatters never call providers, parsers, or the cache. They are the terminal stage of the pipeline and accept only already-resolved data.

---

### Cache: `src/cache/`

**Responsibilities**

- Provide a content-addressable key-value store backed by the local file system.
- Derive a cache key by hashing the full `LLMRequest` payload (model, prompts, temperature, maxTokens) with SHA-256.
- Return a cached `ParsedResponse` on hit; return `null` on miss.
- Store new responses atomically after a successful parse.

**Files**

| File | Purpose |
|---|---|
| `cache.ts` | `Cache` class with `get(key)` and `set(key, value)` |
| `key.ts` | `deriveKey(request: LLMRequest): string` — deterministic SHA-256 |
| `store.ts` | File-backed persistence: one JSON file per cache entry under `.cache/` |
| `index.ts` | Re-exports `Cache` |

```typescript
class Cache {
  get(key: string): ParsedResponse | null;
  set(key: string, value: ParsedResponse): void;
  has(key: string): boolean;
  invalidate(key: string): void;
  clear(): void;
}
```

**Cache key derivation**

The cache key is the hex-encoded SHA-256 of the JSON-serialised `LLMRequest` with keys sorted deterministically:

```
key = sha256(JSON.stringify(sortKeys(request)))
```

This ensures that semantically identical requests always map to the same key regardless of property insertion order.

**Invariant**: The cache is provider-agnostic. It stores `ParsedResponse` objects, not raw HTTP responses. This means a cached result is already parsed and does not require re-parsing on retrieval.

**Invariant**: Cache writes are atomic. The implementation writes to a `.tmp` file and renames it into place to prevent corrupt partial entries from persisting across crashes.

---

## Data Flow

```
YAML Config File
      │
      │ fs.readFile + yaml.parse + schema.validate
      ▼
   Config (typed object)
      │
      │ engine.run(config, providers)
      ▼
┌─────────────────────────────────────────────────────────┐
│  For each PromptTask in config.tasks (parallel):        │
│                                                         │
│  1. deriveKey(request)                                  │
│  2. cache.get(key)                                      │
│     ├── HIT  → ParsedResponse (skip steps 3-5)         │
│     └── MISS →                                         │
│  3. provider.stream(request) → AsyncIterable<Chunk>     │
│  4. parse(chunkStream, format) → ParsedResponse         │
│  5. cache.set(key, parsedResponse)                      │
│                                                         │
│  Collect all TaskResult objects                         │
└─────────────────────────────────────────────────────────┘
      │
      │ TaskResult[]
      ▼
   formatter.format(results, options)
      │
      │ fs.writeFile (atomic)
      ▼
   output/<taskId>-<provider>-<ts>.json
```

---

## Sequence Diagram: Single Request Flow

The following diagram shows the lifecycle of one `PromptTask` that results in a cache miss followed by a successful streamed response.

```
cli.ts         engine/runner.ts    cache/        providers/      parsers/      formatters/
  │                  │               │               │               │               │
  │  run(config)     │               │               │               │               │
  │─────────────────►│               │               │               │               │
  │                  │               │               │               │               │
  │                  │ deriveKey(req) │               │               │               │
  │                  │──────────────►│               │               │               │
  │                  │    key        │               │               │               │
  │                  │◄──────────────│               │               │               │
  │                  │               │               │               │               │
  │                  │  cache.get(key)│               │               │               │
  │                  │──────────────►│               │               │               │
  │                  │    null (miss)│               │               │               │
  │                  │◄──────────────│               │               │               │
  │                  │               │               │               │               │
  │                  │               │ stream(req)   │               │               │
  │                  │───────────────┼──────────────►│               │               │
  │                  │               │               │               │               │
  │                  │               │   chunk 1     │               │               │
  │                  │◄──────────────┼───────────────│               │               │
  │                  │               │   chunk 2     │               │               │
  │                  │◄──────────────┼───────────────│               │               │
  │                  │               │   chunk N     │               │               │
  │                  │◄──────────────┼───────────────│               │               │
  │                  │               │  [stream end] │               │               │
  │                  │               │               │               │               │
  │                  │               │         parse(stream, format) │               │
  │                  │───────────────┼───────────────┼──────────────►│               │
  │                  │               │               │  ParsedResponse│               │
  │                  │◄──────────────┼───────────────┼───────────────│               │
  │                  │               │               │               │               │
  │                  │  cache.set(key, parsedResp)   │               │               │
  │                  │──────────────►│               │               │               │
  │                  │    ok         │               │               │               │
  │                  │◄──────────────│               │               │               │
  │                  │               │               │               │               │
  │  TaskResult      │               │               │               │               │
  │◄─────────────────│               │               │               │               │
  │                  │               │               │               │               │
  │  format(results) │               │               │               │               │
  │─────────────────────────────────────────────────────────────────────────────────►│
  │                  │               │               │               │               │
  │  (writes JSON)   │               │               │               │               │
  │◄─────────────────────────────────────────────────────────────────────────────────│
  │                  │               │               │               │               │
```

---

## Sequence Diagram: Parallel Multi-Provider Request Flow

This diagram shows three providers being called concurrently for the same prompt, with one provider returning a cache hit and the other two making live API calls.

```
engine/runner.ts      cache/      openai          anthropic       gemini
       │                │            │                │               │
       │  [task A]      │            │                │               │
       │  cache.get(keyA)            │                │               │
       │───────────────►│            │                │               │
       │  null (miss)   │            │                │               │
       │◄───────────────│            │                │               │
       │                │            │                │               │
       │  [task B - same prompt, cached]              │               │
       │  cache.get(keyB)            │                │               │
       │───────────────►│            │                │               │
       │  ParsedResponse (HIT)       │                │               │
       │◄───────────────│            │                │               │
       │                │            │                │               │
       │  [task C]      │            │                │               │
       │  cache.get(keyC)            │                │               │
       │───────────────►│            │                │               │
       │  null (miss)   │            │                │               │
       │◄───────────────│            │                │               │
       │                │            │                │               │
       │──── stream(reqA) ──────────►│                │               │
       │                │            │                │               │
       │──── stream(reqC) ─────────────────────────────────────────► │
       │                │            │                │               │
       │  (task B result already available, no I/O)   │               │
       │                │            │                │               │
       │◄── chunk A1 ───────────────│                │               │
       │◄── chunk C1 ─────────────────────────────────────────────── │
       │◄── chunk A2 ───────────────│                │               │
       │◄── chunk C2 ─────────────────────────────────────────────── │
       │    [stream A end]          │                │               │
       │◄── chunk C3 ─────────────────────────────────────────────── │
       │    [stream C end]          │                │               │
       │                │            │                │               │
       │  parse A, parse C (parallel, task B already parsed)         │
       │                │            │                │               │
       │  cache.set(keyA, parsedA)   │                │               │
       │───────────────►│            │                │               │
       │  cache.set(keyC, parsedC)   │                │               │
       │───────────────►│            │                │               │
       │                │            │                │               │
       │  RunResult { tasks: [A, B, C], cacheHits: 1, cacheMisses: 2 }
```

---

## Configuration Schema

YAML config files must conform to the following structure:

```yaml
# llm-config.yaml
version: "1"

defaults:
  temperature: 0.7
  maxTokens: 1024
  systemPrompt: "You are a helpful assistant."

tasks:
  - id: summarise-document
    prompt: "Summarise the following text: {{input}}"
    providers:
      - name: openai
        model: gpt-4o
      - name: anthropic
        model: claude-opus-4-5
      - name: gemini
        model: gemini-1.5-pro
    outputFormat: text    # 'text' | 'json'

  - id: extract-entities
    prompt: "Extract all named entities as JSON: {{input}}"
    providers:
      - name: openai
        model: gpt-4o-mini
    outputFormat: json
    temperature: 0.0      # task-level override

variables:
  input: "path/to/input.txt"   # resolved at runtime

output:
  directory: "./output"
  filenamePattern: "{{taskId}}-{{provider}}-{{timestamp}}.json"
```

**Config resolution order** (later entries override earlier):

1. `defaults` block
2. Provider-level settings within a task
3. Task-level settings
4. CLI flags (`--dry-run`, `--verbose`)

---

## Output Schema

Each output JSON file conforms to the following schema:

```json
{
  "taskId": "summarise-document",
  "provider": "openai",
  "model": "gpt-4o",
  "fromCache": false,
  "durationMs": 1243,
  "request": {
    "model": "gpt-4o",
    "systemPrompt": "You are a helpful assistant.",
    "userPrompt": "Summarise the following text: ...",
    "temperature": 0.7,
    "maxTokens": 1024
  },
  "response": {
    "raw": "The document discusses...",
    "structured": "The document discusses...",
    "outputFormat": "text",
    "parseError": null
  },
  "usage": {
    "promptTokens": 312,
    "completionTokens": 87,
    "totalTokens": 399
  },
  "timestamp": "2026-06-01T14:32:00.000Z"
}
```

---

## Architecture Invariants

The following invariants must be maintained across all changes to the codebase. They encode the load-bearing assumptions that keep the architecture coherent.

### INV-01: Dependency Direction is Strictly Layered

```
cli.ts
  └─► engine/
        ├─► providers/
        ├─► parsers/
        ├─► cache/
        └─► (results passed to) formatters/
```

No module in `providers/`, `parsers/`, `cache/`, or `formatters/` may import from `engine/` or `cli.ts`. Circular imports are prohibited. Violation of this rule breaks the substitutability of every layer.

### INV-02: Providers Implement a Single Interface

All providers must implement the `Provider` interface (defined in `src/providers/base.provider.ts`). The engine interacts with providers exclusively through this interface. No engine code may reference `OpenAIProvider`, `AnthropicProvider`, or `GeminiProvider` by name — only `Provider`.

### INV-03: Cache Keys Are Deterministic and Content-Addressed

The cache key for any `LLMRequest` must be derived solely from the fields of that request, with no time-dependent, session-dependent, or random components. Two `LLMRequest` objects that are deep-equal must always produce the same cache key.

### INV-04: Streaming Is Never Buffered Wholesale Before Parsing

The parser consumes chunks incrementally as they arrive from the provider. Buffering an entire response before beginning assembly is forbidden. This preserves low memory usage for long responses and enables real-time progress output.

### INV-05: Formatters Receive Only Completed, Already-Parsed Results

The formatter layer never receives raw streams, partial results, or provider errors. All error handling and result finalisation occurs in the engine before `TaskResult` objects are passed downstream. A `TaskResult` with a failed parse still carries `parseError` set in `ParsedResponse.parseError`; it does not surface as a thrown exception at the formatter boundary.

### INV-06: File Writes Are Atomic

All writes to output JSON files and all cache entry writes must use the write-to-temp-then-rename pattern. Partial files must never be observable by readers. This applies to both `formatters/file-writer.ts` and `cache/store.ts`.

### INV-07: API Keys Are Never Logged or Serialised

API keys sourced from environment variables are resolved once in `cli.ts` and injected into provider constructors. They must never appear in log output, in the cache, in output JSON files, or in any error message. Provider error messages must be sanitised before propagation if they risk echoing key material.

### INV-08: The Engine Is Stateless Between Runs

The `Engine` class holds no mutable state that persists between calls to `engine.run()`. The `Cache` instance is the only intentional persistence mechanism, and it is injected as a dependency. This means `Engine` can be safely called multiple times in the same process (e.g. in tests) without side effects leaking between runs.

### INV-09: Config Validation Happens at the Boundary

The YAML config is validated against a schema in `cli.ts` before any object is passed to the engine. The engine and all downstream modules may assume that any `Config` or `LLMRequest` they receive is already valid. They must not perform redundant schema validation internally.

### INV-10: Concurrency Is Controlled at the Engine Layer

The maximum number of simultaneous open provider connections is governed by the scheduler in `engine/scheduler.ts`. Neither `cli.ts` nor individual providers impose their own concurrency limits. This centralises backpressure control and prevents accidental thundering-herd behaviour when many tasks are defined in the config.

---

## Error Handling Strategy

| Error type | Where raised | Handling |
|---|---|---|
| Invalid YAML / schema error | `cli.ts` | Print user-friendly message, exit 1 |
| Missing API key | `cli.ts` / provider constructor | Print which key is missing, exit 1 |
| Provider HTTP error (4xx) | `providers/*.ts` | Wrap as `ProviderError`, mark task failed, continue other tasks |
| Provider timeout | `base.provider.ts` | Wrap as `ProviderError` with `reason: 'timeout'` |
| Stream interrupted | `base.provider.ts` | Retry up to `maxRetries` (config), then `ProviderError` |
| Parse extraction failure | `parsers/` | Set `parseError` on `ParsedResponse`, preserve `raw` |
| Cache read/write error | `cache/store.ts` | Log warning, proceed as cache miss (non-fatal) |
| Output write error | `formatters/file-writer.ts` | Surface as fatal error, exit 1 after partial writes |

The engine uses `Promise.allSettled` (not `Promise.all`) for parallel task dispatch so that a failure in one task never cancels other in-flight requests.

---

## Concurrency Model

```
engine/scheduler.ts implements a semaphore:

  maxConcurrent = config.concurrency ?? 5

  ┌──────────────────────────────────────────────────────┐
  │  Task Queue (all tasks from config)                  │
  │  [T1, T2, T3, T4, T5, T6, T7, T8]                   │
  └───────────────────┬──────────────────────────────────┘
                      │ acquire slot (max 5 at once)
  ┌─────────────────────────────────────────────────────┐
  │  Active Slot Pool                                   │
  │  [T1-openai] [T2-anthropic] [T3-gemini] [T4-openai] [T5-anthropic] │
  └─────────────────────────────────────────────────────┘
                      │ release slot on completion
  ┌──────────────────────────────────────────────────────┐
  │  Completed                                           │
  │  [T1-done, cached] [T2-done] ...                    │
  └──────────────────────────────────────────────────────┘
```

Cache hits bypass the semaphore entirely — they do not occupy a concurrency slot.

---

## Extension Points

### Adding a New Provider

1. Create `src/providers/myprovider.provider.ts` implementing `Provider`.
2. Register in `src/providers/index.ts` `createProviders` factory.
3. Add the provider name to the YAML config schema union.
4. No changes required in `engine/`, `parsers/`, `formatters/`, or `cache/`.

### Adding a New Output Format

1. Create a new extractor in `src/parsers/` implementing the extractor interface.
2. Register in `src/parsers/parser-registry.ts`.
3. Add the new `outputFormat` value to the config schema.
4. No changes required in `engine/` or `providers/`.

### Adding a New Formatter

1. Create a new formatter in `src/formatters/`.
2. Wire it in `src/formatters/index.ts` based on a config option.
3. No changes required in `engine/`, `providers/`, `parsers/`, or `cache/`.

### Replacing the Cache Backend

1. Implement the `Cache` interface in a new file (e.g. `redis.store.ts`).
2. Inject the new implementation in `cli.ts`.
3. The engine and all other modules are unaffected.

---

## Dependency Map

```
src/cli.ts
  ├── src/engine/engine.ts
  │     ├── src/engine/runner.ts
  │     │     ├── src/cache/index.ts
  │     │     │     ├── src/cache/cache.ts
  │     │     │     ├── src/cache/key.ts
  │     │     │     └── src/cache/store.ts
  │     │     ├── src/providers/index.ts
  │     │     │     ├── src/providers/base.provider.ts
  │     │     │     ├── src/providers/openai.provider.ts
  │     │     │     ├── src/providers/anthropic.provider.ts
  │     │     │     └── src/providers/gemini.provider.ts
  │     │     └── src/parsers/index.ts
  │     │           ├── src/parsers/stream-assembler.ts
  │     │           ├── src/parsers/json-extractor.ts
  │     │           ├── src/parsers/text-extractor.ts
  │     │           └── src/parsers/parser-registry.ts
  │     └── src/engine/scheduler.ts
  └── src/formatters/index.ts
        ├── src/formatters/json-formatter.ts
        ├── src/formatters/file-writer.ts
        └── src/formatters/summary-renderer.ts

External dependencies (npm):
  openai                  → openai.provider.ts
  @anthropic-ai/sdk       → anthropic.provider.ts
  @google/generative-ai   → gemini.provider.ts
  js-yaml                 → cli.ts (YAML parsing)
  zod                     → cli.ts (config validation)
  commander / yargs       → cli.ts (CLI argument parsing)
```

---

*Last updated: 2026-06-01*
