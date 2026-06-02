# Patterns Extracted from rust-analyzer architecture.md

## What makes it exceptional

### 1. Ground state vs. derived state framing
The Bird's Eye View doesn't describe features — it describes the *fundamental I/O contract*:
- **Ground state**: what the client must supply (source files + CrateGraph)
- **Derived state**: what the system computes (fully-resolved semantic model)
- **Update model**: "client submits a small delta and gets a fresh model"

This framing immediately tells a contributor where to look when something breaks.

### 2. Architecture Invariants are constraints, not descriptions
Bad (description): "the parser parses Rust syntax"
Good (invariant): "the parser is independent of the particular tree structure and
particular representation of the tokens" — this explains a *non-obvious design choice*
that would surprise someone who violated it.

Every strong invariant answers: "What would break silently if you ignored this?"

### 3. API Boundaries are first-class concepts
rust-analyzer names 3 explicit API boundaries:
- `syntax` — useful standalone without semantic info
- `hir` — the "library" façade for semantic analysis
- `ide` — the consumer API, talking in editor terms (offsets, labels) not compiler terms

For each, it explains *what crosses the boundary* and *what doesn't*.
The `ide` invariant is especially strong: "syntax trees and hir types are generally
absent from the API (but used heavily in the implementation)"

### 4. Cross-cutting concerns are system-specific, not generic
Bad: "we use structured logging"
Good (Cancellation section): "If a thread does salsa-based computation and notices
that the counter is incremented, it panics with a special value (see `Canceled::throw`).
That is, rust-analyzer requires unwinding."

This tells you *exactly* what happens and *why*, including consequences ("requires unwinding").

### 5. Testing invariants protect the architecture
The testing section contains 4 explicit invariants:
- Tests don't use libcore/libstd (ensures fast execution)
- Tests are data-driven and don't test the API (allows API refactoring)
- All code invariants are tested by `#[test]` (no CI-only checks)
- Tests don't depend on external resources (perfectly reproducible)

These protect the architecture from well-intentioned erosion.

---

## Anti-patterns to avoid

### Avoid: Module inventory without invariants
```
### `src/utils`
Contains utility functions used throughout the codebase.
```
This adds zero value. If a module has no interesting invariants, it probably
shouldn't be in the architecture doc.

### Avoid: Diagrams that show everything
A diagram with 30 boxes and 50 arrows teaches nothing. Each diagram should answer
one specific question ("how does a request flow?" or "which modules are independent?").

### Avoid: Generic cross-cutting concerns
"We use structured logging" or "errors return Result types" — these are too generic.
Every concern should have a *specific implementation detail* that would surprise
someone coming from a different codebase.

### Avoid: Present-tense feature descriptions
"The IDE supports completion, go-to-definition, and rename" — this is a README,
not an architecture doc. Architecture docs describe *how* the system is structured,
not *what* it does.

### Avoid: Missing the "why" on design choices
"The parser produces events rather than a tree directly" — OK, but *why*?
rust-analyzer explains: "Token independence allows us to parse both text-based
source code and tt-based macro input. Tree independence allows us to more easily
vary the syntax tree implementation."

---

## Sentence patterns worth borrowing

For invariants:
- "X deliberately knows nothing about Y"
- "X is the only place that knows about Z"
- "X never does IO / reads from disk / talks to the network"
- "X is fully determined by [specific input], with no global context needed"
- "The core invariant we maintain is [specific, testable claim]"

For API boundaries:
- "X is an **API Boundary**. If you think about using this system as a library, X is the façade."
- "X's API is built out of POD types with public fields"
- "All arguments and return types are conceptually serializable"

For the Bird's Eye View:
- "On the highest level, [system name] is a thing which accepts [input] and produces [output]"
- "The underlying engine makes sure that [property] is computed [how]"
- "The client can submit [delta] and get [fresh result]"
