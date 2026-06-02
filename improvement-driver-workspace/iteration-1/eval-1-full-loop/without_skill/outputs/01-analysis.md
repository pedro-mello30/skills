# Codebase Analysis — OS Project

**Date:** 2026-05-29  
**Branch:** spec-0003-track-d-timeout  
**Method:** manual exploration → ranked improvements → spec → implementation

---

## What the codebase is

A personal **model-agnostic AI operating layer** built through Spec-Driven Development (SDD).
Architecture snapshot:

| Layer | Purpose | Key files |
|---|---|---|
| Constitution (`v1`) | Immutable principles (Art. I–VII) | `.os/constitution.md` |
| Canonical artifacts | Skills / tools / workflows / agents as YAML | `.os/artifacts/` |
| Schemas | JSON Schema for every artifact type | `.os/schemas/` |
| Policies | RBAC grants, data classification, model routing | `.os/policies/` |
| Runtime (`L3`) | Synchronous single-process executor | `.os/bin/runtime.py` |
| Observability | Append-only audit log + MLflow traces | `.os/bin/audit.py`, `observability.py` |
| Enforcement | Per-attempt timeout + cooperative cancel | `.os/bin/enforcement.py` (Track D) |
| Signal log | Operator inbox for approval / resume / cancel | `.os/bin/signal_log.py` (Track B) |
| Validation | `make validate` checks every artifact and runtime rule | `.os/bin/validate.py` |
| Tests | 211 passing, 3 skipped | `.os/tests/` |

**Spec progression:**
- 0001 — Foundation (done)
- 0002 — L3 Runtime + observability (done)
- 0003 — Self-Healing Runtime: Tracks A (schemas) and B (signal log) and D (timeout enforcement) landed; Tracks C, E–H not yet built
- 0004 — Hatchet durable-execution render target (drafted, not started)

---

## Gap inventory

| Gap | Category | Severity |
|---|---|---|
| `runtime.py` has **no retry loop** (Spec 0003 Track C) | Missing feature | High |
| `runtime.py` has **no suspend/resume** (Spec 0003 Track E) | Missing feature | High |
| `enforcement.py` exists but `_dispatch()` in `runtime.py` **never calls it** | Integration gap | High |
| `check_workflow_determinism` is a **stub** that always passes | Validation gap | Medium |
| `runtime.py` has no `signal` / `resume` CLI subcommands | UX gap | Medium |
| Workflow `runner_class` still hard-blocked to `local` by validation rule | Roadmap constraint | Medium |
| No crash-detection at `runtime.py run` start | Missing feature | Medium |
| `AuditWriter.__del__` silently suppresses close errors | Reliability concern | Low |
| No `make runtime-resume` or `make runtime-signal` targets | Integration gap | Low |
| `audit.py`'s `close()` method derives event_type from a `kind` kwarg in an awkward way | Code quality | Low |

---

## Highest-signal observations

1. **`enforcement.py` is dead code.** Track D shipped a complete, tested module (`run_with_enforcement`, cooperative + hard paths, `CooperativeRuntime`), but `runtime.py`'s `_dispatch()` method still calls `tool.run(inputs)` directly. Every test that exercises `_dispatch` bypasses timeout enforcement entirely. This is the single highest-leverage integration point because it unblocks strict-mode, Spec 0004 durable-tier eligibility, and all Track E suspend/resume logic that depends on per-attempt outcomes.

2. **Track C (retry loop) is completely absent.** The `_run_step` method loops once per step. The spec (§4.2) defines a full retry envelope with `tool.retry_scheduled` / `tool.retry_refused` events and deterministic jitter backoff. Without it, `idempotent: true` declarations in tool manifests have no operational meaning.

3. **The stub `check_workflow_determinism` hides future risk.** Track F AST check is explicitly deferred, but the stub always passes, giving a false green on `make validate`.
