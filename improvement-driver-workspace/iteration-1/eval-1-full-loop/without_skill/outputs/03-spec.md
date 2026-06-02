# Spec: Wire enforcement.py into runtime.py._dispatch()

**ID:** improvement-1  
**Parent spec:** Spec 0003 Track D integration  
**Status:** implementation-ready  
**Constitution:** v1  

---

## 1. Problem

`enforcement.py` (`.os/bin/enforcement.py`) was landed in Track D with a complete, tested API:

```python
run_with_enforcement(tool, inputs, *, timeout_ms, enforcement_class, cancel_flag)
    -> tuple[str, Any]
    # ("ok", ToolResult) | ("timeout", None) | ("cancelled", None) | ("exception", Exception)
```

`runtime.py._dispatch()` — the **single chokepoint** for all `BaseTool.run()` calls — still calls `tool.run(inputs)` directly, bypassing enforcement entirely. Every tool that declares `timeout_ms` or `enforcement_class: hard` runs without those contracts being honored.

**Constitutional violations:**
- Art. IV: `tool.timeout_ms` is a declared side-effect constraint; ignoring it means execution proceeds beyond what the artifact's contract permits.
- Art. V: `enforcement_class: hard` on a tool declares a maturity-level requirement; the runtime ignoring it means the maturity level is nominal, not operational.

---

## 2. Goals / Non-goals

**Goals:**
- `_dispatch()` calls `run_with_enforcement()` instead of `tool.run()` directly.
- `_dispatch()` reads `timeout_ms` and `enforcement_class` from the tool's manifest via a manifest-accessor helper (or inferred from the `BaseTool` instance).
- The four-outcome tuple maps to the existing `(status, error_type)` return cleanly.
- A `cancel_flag` threading.Event is threaded through from the executor to `_dispatch`.
- All existing tests remain green; new tests cover timeout + cancelled outcomes.
- `_dispatch()` remains injectable (the seam for the Hatchet tier in Spec 0004).

**Non-goals:**
- No retry loop (that is Track C, Rank 2 above).
- No suspend/resume (Track E).
- No new audit event types beyond mapping existing ones (`tool.exception(error_type=timeout)`, `tool.exception(error_type=cancelled)`).
- No changes to `enforcement.py` itself.

---

## 3. Constitutional alignment

| Article | Alignment |
|---|---|
| **Art. III** | `enforcement_class` defaults to `cooperative`; `timeout_ms` defaults to the config `default_retry_policy.max_interval_ms`-equivalent if absent (fail-safe: if missing, use a generous default and log a warning). Deny-by-default shape preserved. |
| **Art. IV** | `tool.exception(error_type=timeout)` and `tool.exception(error_type=cancelled)` are already defined in §5.3 of Spec 0003. No new event types needed; map outcomes to existing taxonomy. |
| **Art. V** | `enforcement_class: hard` now operationally honored, not nominal. |

---

## 4. Design

### 4.1 Manifest fields on tool instance

The `BaseTool` instance doesn't carry manifest metadata today. Two options:
1. Pass `timeout_ms` and `enforcement_class` as arguments to `_dispatch()` (cleaner separation — `ToolRegistry` reads the manifest, executor passes them forward).
2. Attach them as attributes on the instance in `ToolRegistry.instantiate()`.

**Selected: option 1.** `_dispatch()` signature becomes:

```python
def _dispatch(
    self,
    tool: BaseTool,
    inputs: dict,
    tool_event_id: str,
    *,
    timeout_ms: float,
    enforcement_class: str,
    cancel_flag: threading.Event,
) -> tuple[str, str | None]:
```

`_run_step()` already reads the manifest via `ToolRegistry`; it passes the extracted fields to `_dispatch()`.

### 4.2 Manifest field extraction in `_run_step`

After `tool = self._registry.instantiate(tool_id)` succeeds, read the manifest:

```python
manifest_p = artifact_path(self._root, "tool", tool_id)
manifest = yaml.safe_load(manifest_p.read_text())
timeout_ms = float(manifest.get("timeout_ms", 30_000))   # 30s fallback
enforcement_class = manifest.get("enforcement_class", "cooperative")
```

### 4.3 `cancel_flag` threading

`RuntimeExecutor` gains a `self._cancel_flag: threading.Event` initialized in `__init__`. It is passed into `_dispatch` on every call. (The cancel flag will be set by the Spec 0003 Track E signal consumption path; for now it is never set during a normal run — no behavior change.)

### 4.4 Outcome mapping

```python
# Inside _dispatch, replacing the bare tool.run(inputs) call:
from enforcement import run_with_enforcement

outcome, payload = run_with_enforcement(
    tool, inputs,
    timeout_ms=timeout_ms,
    enforcement_class=enforcement_class,
    cancel_flag=cancel_flag,
)

if outcome == "ok":
    result: ToolResult = payload
    outputs_digest = _digest(result.get("data"))
    self._audit.record(tool_event_id, "tool.returned", ok=result.get("ok", False), outputs_digest=outputs_digest)
    return ("succeeded", None) if result.get("ok") else ("failed", "tool_result_failure")

elif outcome == "timeout":
    self._audit.record(tool_event_id, "tool.exception", error_type="timeout", exception_class="TimeoutError", message_digest="0000000000000000")
    return ("failed", "timeout")

elif outcome == "cancelled":
    self._audit.record(tool_event_id, "tool.exception", error_type="cancelled", exception_class="CancelledError", message_digest="0000000000000000")
    return ("failed", "cancelled")

else:  # "exception"
    exc = payload
    self._audit.record(tool_event_id, "tool.exception", error_type="tool_runtime_exception", exception_class=type(exc).__name__, message_digest=_message_digest(exc))
    return ("failed", "tool_runtime_exception")
```

### 4.5 Injectability (Spec 0004 seam)

`RuntimeExecutor.__init__` gains an `enforcer` parameter (default `run_with_enforcement`). This preserves the existing DI pattern (clock, authorizer, audit_writer, tool_registry are all injectable) and gives Spec 0004's Hatchet tier a seam to substitute its own dispatcher.

---

## 5. Acceptance criteria

| # | Criterion |
|---|---|
| AC1 | All 211 existing tests remain green after the change. |
| AC2 | A test with a cooperative tool that sleeps 10s and `timeout_ms=100` produces `step.status="failed"`, `error_type="timeout"`, and the step completes within ~200ms. |
| AC3 | A test with `cancel_flag.set()` before `_dispatch` is called produces `step.status="failed"`, `error_type="cancelled"`. |
| AC4 | A test with a tool that raises an exception produces `error_type="tool_runtime_exception"` (unchanged behavior). |
| AC5 | A test with `enforcement_class="hard"` and a tool that sleeps past `timeout_ms` produces `error_type="timeout"` and the subprocess is killed. |
| AC6 | `RuntimeExecutor` with injected `enforcer=my_mock` calls the mock, not the real `run_with_enforcement`. |

---

## 6. Files changed

| File | Change |
|---|---|
| `.os/bin/runtime.py` | `_dispatch()` signature extended; `run_with_enforcement` import added; `cancel_flag` attribute on executor; manifest read in `_run_step`. |
| `.os/tests/test_enforcement_integration.py` | New test file — AC2–AC6. |
