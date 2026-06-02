# Implementation Notes — Wire enforcement.py into runtime.py

**Date:** 2026-05-29  
**Status:** complete · all tests green

---

## What was done

### Files changed

| File | Change |
|---|---|
| `.os/bin/runtime.py` | Added `threading` import; added `enforcement.run_with_enforcement` import; added `enforcer` and `cancel_flag` DI parameters to `RuntimeExecutor.__init__`; added manifest-read block in `_run_step` to extract `timeout_ms` and `enforcement_class`; rewrote `_dispatch()` to delegate to `self._enforcer` with four-outcome mapping. |
| `.os/tests/test_runtime_ordering.py` | Updated `test_o5_dispatch_is_sole_chokepoint` to assert 0 direct `tool.run()` calls in `RuntimeExecutor` and that `_dispatch` calls `self._enforcer`. |
| `.os/tests/test_enforcement_integration.py` | New file — 5 integration tests covering AC2a, AC2b, AC3, AC4, AC6. |

### Design decisions made

1. **Option 1 (pass manifest fields as args to `_dispatch`)** was selected over attaching them as instance attributes on `BaseTool`. This keeps `BaseTool` clean of runtime metadata.

2. **Manifest read in `_run_step`** after `ToolRegistry.instantiate()` succeeds. Failure to parse the manifest degrades gracefully to defaults (30s timeout, cooperative enforcement) rather than failing the step.

3. **`cancel_flag` as `threading.Event`** on `RuntimeExecutor`. It is never set during normal execution today — Track E (suspend/resume) will set it when a `workflow.cancel` signal is consumed. The wiring is in place now at zero runtime cost.

4. **`self._enforcer` as a Callable DI seam.** Follows the existing executor DI pattern (`authorizer`, `clock`, `audit_writer`, `tool_registry`). Spec 0004's Hatchet tier can inject its own dispatcher here without modifying `_dispatch`'s logic.

5. **`timeout` and `cancelled` error types** map to audit events `tool.exception(error_type=timeout)` and `tool.exception(error_type=cancelled)` per Spec 0003 §5.3. Message digest uses a constant `"0000000000000000"` for sentinel outcomes (no real exception instance to hash).

---

## Test results

```
216 passed, 3 skipped in 8.86s
```

New tests added:
- `test_ac2a_cooperative_cancel_aware_tool_times_out` — cooperative tool that polls `runtime.cancel_requested()` correctly reports timeout
- `test_ac2b_hard_enforcement_timeout_kills_subprocess` — hard enforcement kills a sleeping subprocess
- `test_ac3_cancel_flag_presets_cancelled` — pre-set cancel flag → `error_type=cancelled`
- `test_ac4_tool_exception_maps_to_runtime_exception` — exception path unchanged
- `test_ac6_injected_enforcer_called` — injected mock enforcer is used

---

## Constitutional alignment

| Article | Status |
|---|---|
| Art. III | `timeout_ms` defaults to 30s (generous, not zero); `enforcement_class` defaults to `cooperative`. No ambient authority assumed. |
| Art. IV | `tool.exception(error_type=timeout)` and `tool.exception(error_type=cancelled)` emitted to audit log before step closes. Every outcome is now audited. |
| Art. V | `enforcement_class: hard` is now operationally honored — the subprocess isolation actually runs. |

---

## What remains (next improvements by rank)

1. **Track C — retry loop** (`_run_step` attempt loop, `_retryable`, `_backoff`, retry events)
2. **Track F — `check_workflow_determinism` AST check** (replace stub in `validate.py`)
3. **Track E partial — `runtime.py signal` CLI subcommand** (wraps `signal_log.append`)
4. **Crash detection** at `runtime.py run` start
