# Spec 0005 — Workflow Determinism Guard: AST-checked enforce of the seam-OSS-later invariant

Status: draft · Date: 2026-05-29 · Constitution: v1 · Method: Spec-Driven Development (Spec-Kit style)

## 1. Problem

Spec 0003 §3 states a "Determinism sub-invariant":

> Workflow-side code in `.os/bin/runtime.py` reads neither wall clock nor
> non-replayable randomness. Audit-log replay must reach the same suspend point
> given the same audit history.

This invariant is the load-bearing promise for the seam-OSS-later path: a future
spec can decorate the workflow executor body with `@workflow.defn` (Temporal) or
its equivalent only if that body is deterministic today.

Spec 0003 §6.5 names the enforcement rule (`check_workflow_determinism`, Track F
T24–T25), and `validate.py:604` contains an explicit stub comment:

```python
# Rule 6: check_workflow_determinism — STUB; full impl lands in Track F.
# The placeholder passes unconditionally.
```

So the invariant is stated in the spec, reserved in the validator, and enforced
nowhere. Any author who introduces `time.time()`, `random.random()`, or `uuid.uuid4()`
in workflow-side functions will pass `make validate` silently — the guard Spec 0003
promised does not exist.

## 2. Goals / Non-goals

**Goals**
- Replace the `check_workflow_determinism` stub in `validate.py` with a real
  AST-based check that fails `make validate` when workflow-side functions contain
  forbidden non-deterministic calls.
- Define and encode in `runtime.py` the lists `_WORKFLOW_SIDE_FUNCTIONS` and
  `_ALLOWED_NONDETERMINISTIC_CALLS` that the validator reads (making the
  allow/deny boundaries explicit and machine-readable, not buried in the validator).
- Ship two validation tests covering the four synthetic source cases from Spec 0003
  T25: forbidden call in workflow-side → fails; allow-listed call in workflow-side →
  passes; forbidden call in activity-side → passes; real `runtime.py` after this spec
  → passes.
- Update `make validate` documentation so the new failure message is self-explaining
  (cites `file:line` and the offending symbol).

**Non-goals (YAGNI)**
- No Temporal OSS SDK integration or runtime decorators in this spec (that is Spec
  0004+ work; this spec only makes the invariant checkable).
- No dynamic or cross-module determinism analysis (only the functions listed in
  `_WORKFLOW_SIDE_FUNCTIONS` inside `runtime.py` are checked; third-party library
  calls are out of scope).
- No enforcement beyond `make validate` (no CI gate change, no pre-commit hook);
  the check runs when the developer runs validate, consistent with all other rules.
- No re-audit of existing tests for determinism violations (the existing test suite
  passes today; this spec only adds a new rule that also passes against current code).

## 3. Constitutional alignment

This spec inherits `/.os/constitution.md`. Every decision below passes the check.

- **Art. I — Canonical = SoT.** The allow/deny lists (`_WORKFLOW_SIDE_FUNCTIONS`,
  `_ALLOWED_NONDETERMINISTIC_CALLS`) live as Python constants in `runtime.py`,
  making `runtime.py` the single source of truth for what counts as "workflow-side"
  and what is an acceptable non-deterministic call. The validator reads them; it does
  not duplicate them.
- **Art. II — Adapters decide nothing.** The new validator rule is a read-only static
  check: it parses, walks, and reports. It does not alter runtime behavior, does not
  write to any artifact, and makes no policy/routing decision.
- **Art. III — Deny by default.** Any call not explicitly allow-listed (`_ALLOWED_NONDETERMINISTIC_CALLS`)
  is denied if it appears in a workflow-side function and matches the closed forbidden
  list. The list is closed and opt-in for additions.
- **Art. IV — Every side-effect is accountable.** The validator itself has no
  side-effects; it only emits a failure record to stdout. No audit events are affected.
- **Art. V — Maturity-bound.** This spec advances Track F of Spec 0003, a
  platform-substrate task at the current L2→L3 boundary. It does not claim L3
  promotion.

## 4. Architecture

### 4.1 Marker constants in `runtime.py`

Define two module-level constants that make the determinism boundary machine-readable
without requiring the validator to hard-code function or symbol names.

- `_WORKFLOW_SIDE_FUNCTIONS: list[str]` — names of functions in `runtime.py` that
  constitute the "workflow-side" body (the ones that would become `@workflow.defn` in
  a Temporal future). The ensemble must decide the minimal and correct set given the
  current executor shape.
- `_ALLOWED_NONDETERMINISTIC_CALLS: frozenset[str]` — dotted symbols (e.g.
  `"time.monotonic"`) that are permitted in workflow-side functions despite being
  technically non-deterministic (e.g., monotonic clock for duration measurement).

The validator reads these constants from the parsed AST of `runtime.py`; no separate
config file or import is needed.

### 4.2 Forbidden-call taxonomy (closed list)

Define the closed list of dotted symbols that are unconditionally forbidden in
workflow-side functions. The ensemble must propose a well-justified list anchored to
the Spec 0003 §3 prose ("neither wall clock nor non-replayable randomness") and any
additional symbols with equivalent non-deterministic properties.

Minimum coverage per Spec 0003 T24:
`time.time`, `time.time_ns`, `datetime.datetime.now`, `datetime.datetime.utcnow`,
`random.*` (all members), `os.urandom`, `uuid.uuid1`, `uuid.uuid4`, `secrets.*`
(all members).

The ensemble must also decide: how to match `random.*` and `secrets.*` as wildcard
module references in the AST (attribute access vs. import alias handling).

### 4.3 AST walker implementation

The core of Rule 6. The walker:
1. Reads `_WORKFLOW_SIDE_FUNCTIONS` from the already-parsed `runtime.py` AST
   (parsed once per `validate_healing` call; shared with existing rules).
2. For each function in the list, walks its AST subtree.
3. For each `ast.Call` node, resolves the callee to a dotted name.
4. Checks the dotted name against the forbidden list (with wildcard expansion for
   module-level patterns like `random.*`).
5. Checks it is NOT in `_ALLOWED_NONDETERMINISTIC_CALLS`.
6. If forbidden and not allow-listed: appends a failure of the form
   `"runtime.py:<lineno>: workflow-side function '<fn_name>' calls non-deterministic symbol '<dotted_name>'"`.

The walker must handle: direct calls (`time.time()`), attribute calls
(`datetime.datetime.now()`), calls through a local alias (`from random import
choice; choice(...)`), and nested function definitions inside workflow-side functions.

### 4.4 Integration into `validate.py` Rule 6

Replace the stub at `validate.py:604` with a call to the new walker. The walker
receives the path to `runtime.py` (resolvable from `root`), parses it (or reuses a
cached parse), and appends any violations to the shared `failures` list.

No new function signature is needed at the `validate_healing(root)` level — the
change is internal to that function body.

### 4.5 Test cases (`test_validate_healing.py`)

Four synthetic source strings (covering Spec 0003 T25) plus one live-file assertion:

1. Workflow-side function contains `time.time()` → validation fails with the
   `file:line` message.
2. Workflow-side function contains `time.monotonic()` (allow-listed) → passes.
3. Activity-side function (not in `_WORKFLOW_SIDE_FUNCTIONS`) contains `time.time()`
   → passes (only workflow-side is checked).
4. Workflow-side function contains `uuid.uuid4()` → fails.
5. Real `runtime.py` as of this spec → passes unconditionally (regression guard).

## 7. Testing / verification

- `make validate` must pass against the current codebase (the new rule must not
  introduce a spurious failure in existing code).
- `make validate` must fail with a `file:line`-bearing message if `time.time()` is
  added to any function listed in `_WORKFLOW_SIDE_FUNCTIONS`.
- All five test cases in §4.5 pass under `make test`.
- The stub comment at `validate.py:604` is replaced; the word "STUB" no longer
  appears in the healing rule block.
- `scripts/score_improvements.py` can be re-run post-implementation to confirm
  IQS would score higher with `confidence` raised to 1.0 (the gap was uncertainty
  about scope; this spec closes it).

## 8. Decisions (locked)

None yet — decisions are discovered and locked during ensemble design in Phase 3.
They will be appended here and mirrored into `metadata.yml`.

## 9. Sequencing

1. **§4.1** — Add `_WORKFLOW_SIDE_FUNCTIONS` and `_ALLOWED_NONDETERMINISTIC_CALLS`
   to `runtime.py`. This is the input the validator reads; must land first.
2. **§4.2** — Define the closed forbidden-call taxonomy. Informs §4.3 implementation.
3. **§4.3** — Implement the AST walker (self-contained module function).
4. **§4.4** — Wire the walker into `validate.py` Rule 6, replacing the stub.
5. **§4.5** — Add the five test cases to `test_validate_healing.py`.
6. **§7** — Run `make validate && make test`; confirm zero regressions.

## 10. References

- Spec 0003 §3 (Determinism sub-invariant), §6.5 (Track F, T24–T25)
- `validate.py:604` (stub comment)
- `runtime.py` (workflow executor; seam-OSS-later context)
- OS Constitution v1 Art. I–V
- `maturity/ladder.md` (L2→L3 platform-substrate context)
