# Ranked Improvement Ideas — OS Project

Scoring: **Impact × Effort⁻¹ × Risk⁻¹** (informal), aligned to the AQS rubric in the constitution.

---

## Rank 1 — Wire `enforcement.py` into `runtime.py._dispatch()` ★★★★★

**What:** Replace the bare `tool.run(inputs)` call in `_dispatch()` with `run_with_enforcement(tool, inputs, timeout_ms=..., enforcement_class=..., cancel_flag=...)`, reading `timeout_ms` and `enforcement_class` from the tool manifest. Map the four-outcome tuple `("ok"|"timeout"|"cancelled"|"exception", payload)` to the existing `(status, error_type)` return.

**Why top rank:**
- `enforcement.py` is already complete and tested — this is purely integration, not new design.
- Closes the #1 constitutional gap: Art. IV requires every side-effect to be accountable; a tool that ignores its declared `timeout_ms` violates the letter of the spec.
- Unblocks `mode: strict` (which requires `enforcement_class: hard`) from being a dead config value.
- Required before Spec 0004 (Hatchet tier) can progress — the durable tier maps canonical `timeout_ms` → Hatchet `execution_timeout`; if the local tier ignores it, the contract is incoherent.
- Estimated effort: ~1–2 hours (well-scoped, clear test surface already exists).

**Risk:** Low. `enforcement.py` has full unit tests; `runtime.py` tests use injectable `clock` and `authorizer`, so adding an injectable `enforcer` is the same pattern.

---

## Rank 2 — Implement the retry envelope (Spec 0003 Track C) ★★★★

**What:** Wrap `_run_step`'s per-step body in an attempt loop. Add `_retryable()`, `_backoff()`, emit `tool.retry_scheduled` / `tool.retry_refused` events. Read `retry_policy` from tool manifest (or `default_retry_policy` from runtime config).

**Why high rank:**
- `idempotent: true` on `static-analyzer` has zero operational meaning without this.
- Required by Spec 0004 (non-idempotent → `retries=0` mapping).
- Well-specified in Spec 0003 §4.7 and tasks.md T9–T12.

**Risk:** Medium. Retry × timeout interactions need care; the spec's hard non-retryable taxonomy must be respected.

---

## Rank 3 — Replace the `check_workflow_determinism` stub with a real AST check ★★★

**What:** Implement Track F: parse `.os/bin/runtime.py` with `ast.parse`, walk workflow-side functions, reject `time.time`, `random.*`, `datetime.now`, `uuid.uuid4`, `os.urandom`, `secrets.*`.

**Why:**
- The stub always passes, giving a false sense of safety.
- The Temporal-OSS-swap promise (D37 in Spec 0003 / Spec 0004) depends on determinism.
- Pure Python stdlib; no dependencies.

**Risk:** Low. Bounded scope; false positives managed via `_ALLOWED_NONDETERMINISTIC_CALLS` list.

---

## Rank 4 — Add `runtime.py signal` and `resume` CLI subcommands (Track E partial) ★★★

**What:** Add `signal` subcommand (thin `signal_log.append()` wrapper — already fully implemented in `signal_log.py`). Add `resume` subcommand that reads the audit log, finds the last `workflow.suspended`, validates, and re-runs from that point.

**Why:**
- `signal_log.py` exists and is tested; the CLI wiring is the remaining gap.
- Without `resume`, suspended workflows are permanent failures.

**Risk:** Medium-High. Resume + deterministic replay is the most complex piece of Track E.

---

## Rank 5 — Add crash detection to `runtime.py run` start ★★

**What:** Scan the audit log at run start for `workflow.opened` with no terminal event. Emit `runtime.detected_crash` and print an operator-facing message.

**Why:** Completes the operator experience loop. Currently a crashed run leaves no diagnostic.

**Risk:** Low. Read-only audit scan at startup; no execution change.

---

## Selected for implementation: Rank 1

Wire `enforcement.py` into `runtime.py._dispatch()`. This is the highest-value, lowest-risk, most bounded integration work available in the codebase today.
