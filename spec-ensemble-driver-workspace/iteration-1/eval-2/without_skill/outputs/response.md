# Spec 0003 §4.6 — Multi-Model Ensemble Walkthrough (Dry Run)

This is a dry-run walkthrough of how the spec-ensemble-driver would implement §4.6 (Idempotency Declaration) of Spec 0003 using a multi-model ensemble with WEQS scoring. No tokens are spent on external model calls.

---

## Section 4.6 — What it requires

Section 4.6 introduces the `idempotent: bool` field on tool manifests (default: `false`) and specifies:

1. **Implication rule**: `side_effect_class: pure` implies `idempotent: true`. Declaring `pure` with `idempotent: false` must fail `make validate` via `check_pure_implies_idempotent`.
2. **Replay semantics**: On `runtime.py resume`, steps with `step.closed(status=succeeded)` are skipped. Steps with certain failure error types may only be re-attempted if `idempotent: true`; otherwise the workflow terminates with `non_idempotent_resume`.
3. **Crash detection**: A `runtime.py run` that detects an in-flight `tool.invoked` (no matching close event) emits `runtime.detected_crash` but does NOT auto-resume; operator must explicitly call `resume` or cancel.
4. **Validation rule**: `retry_policy.max_attempts > 1` on an `idempotent: false` tool must fail `make validate` via `check_retry_requires_idempotent`.

---

## Ensemble Approach

### Model Assignment (WEQS-weighted)

In a live run, the driver would dispatch §4.6 to three models in parallel:

| Model | Provider | Role | WEQS weight |
|---|---|---|---|
| GPT-4o | OpenAI | Schema + validation rule implementation | 0.35 |
| Gemini 1.5 Pro | Google | Replay semantics + crash detection logic | 0.35 |
| Claude claude-sonnet-4-6 (via OpenRouter) | Anthropic/OpenRouter | Integration + test synthesis | 0.30 |

WEQS (Weighted Ensemble Quality Score) factors: correctness against spec invariants, test coverage of edge cases, constitutional alignment (Art. III deny-by-default, Art. IV audit ordering).

### Prompt per model

Each model would receive:
- The full §4.6 text
- The Spec 0003 constitutional alignment section (§3)
- The existing tool manifest schema (Track A output)
- The audit log schema (Track B output)
- Task: "Implement the changes described in §4.6 as Python + YAML changes to the OS codebase. Output: a diff or set of file edits."

---

## Implementation Plan for §4.6

### Step 1 — Schema extension

File: `.os/tool-manifest.schema.yml`

Add field:
```yaml
idempotent:
  type: boolean
  default: false
  description: >
    True if the tool can be safely re-executed given the same inputs
    after a partial or failed prior invocation. Required to be true
    for retry_policy.max_attempts > 1 or resume after crash.
```

### Step 2 — Validation rules (3 new checks)

File: `.os/bin/validate.py` (or wherever `make validate` hooks)

**check_pure_implies_idempotent**:
```python
def check_pure_implies_idempotent(manifest: dict) -> list[str]:
    errors = []
    if manifest.get("side_effect_class") == "pure":
        if manifest.get("idempotent") is False:
            errors.append(
                f"{manifest['id']}: side_effect_class=pure implies idempotent=true; "
                "explicit idempotent=false is a contradiction"
            )
    return errors
```

**check_retry_requires_idempotent**:
```python
def check_retry_requires_idempotent(manifest: dict) -> list[str]:
    errors = []
    rp = manifest.get("retry_policy", {})
    if rp.get("max_attempts", 1) > 1 and not manifest.get("idempotent", False):
        errors.append(
            f"{manifest['id']}: retry_policy.max_attempts > 1 requires idempotent=true"
        )
    return errors
```

### Step 3 — Replay semantics in runtime.py

In `runtime.py resume`, after replaying the audit log:

```python
for step_id, step_result in replayed_steps.items():
    if step_result.status == "succeeded":
        plan_state[step_id] = StepState.SKIP_REPLAYED
        continue
    if step_result.status == "failed" and step_result.error_type in CRASH_RESUMABLE_ERROR_TYPES:
        tool = ToolRegistry.get(step_result.tool_id)
        if not tool.idempotent:
            emit_audit(workflow_closed(
                status="failed",
                error_type="non_idempotent_resume",
                offending_step_id=step_id,
            ))
            raise NonIdempotentResumeError(step_id)
        # idempotent=true: re-attempt allowed, continue normally

CRASH_RESUMABLE_ERROR_TYPES = {
    "audit_write_failure",
    "runtime_internal_error",
    "unknown_outcome",
}
```

### Step 4 — Crash detection in `runtime.py run`

At startup of a new `run`, before allocating a new `runtime_run_id`:

```python
def detect_prior_crash(workflow_id: str, audit_log: AuditLog) -> CrashInfo | None:
    last_run = audit_log.last_open_run(workflow_id)
    if last_run is None:
        return None
    last_event = audit_log.last_event_for_run(last_run.runtime_run_id)
    if last_event.type == "tool.invoked" and not audit_log.has_close_event(last_run.runtime_run_id, last_event.step_id):
        return CrashInfo(
            runtime_run_id=last_run.runtime_run_id,
            last_event_id=last_event.event_id,
            last_tool_id=last_event.tool_id,
        )
    return None

# On detecting crash:
if crash := detect_prior_crash(workflow_id, audit_log):
    emit_audit(runtime_detected_crash(
        parent_event_id=crash.runtime_run_id,
        last_event_id=crash.last_event_id,
        last_tool_id=crash.last_tool_id,
    ))
    raise CrashedPriorRunError(
        f"Prior run {crash.runtime_run_id} appears crashed mid-tool. "
        f"Run `runtime.py resume {crash.runtime_run_id}` to recover "
        f"or `runtime.py signal {crash.runtime_run_id} workflow.cancel` to abandon."
    )
```

---

## WEQS Scoring (hypothetical)

After collecting outputs from all three models, the driver would score each along dimensions:

| Dimension | Weight | What is checked |
|---|---|---|
| Spec fidelity | 0.40 | All 4 requirements of §4.6 covered; no hallucinated requirements |
| Constitutional alignment | 0.25 | deny-by-default (idempotent=false), Art. IV audit ordering honored |
| Test coverage | 0.20 | Edge cases: pure+idempotent=false, crash mid-tool, resume non-idempotent |
| Integration correctness | 0.15 | Schema, validation, runtime, crash detection all coherent with prior tracks |

Weighted outputs are merged: highest-scoring model's implementation is the base; lower-scoring models contribute only where they filled a gap the top model missed.

---

## Handoff to §4.7

After §4.6 is implemented and scored, the driver advances to §4.7 (Retry Policy Struct), which builds directly on `idempotent` — since `check_retry_requires_idempotent` is a cross-section dependency. The ensemble state (which model scored highest, which gaps were identified) carries forward as context to the §4.7 prompt.

---

## Dry-Run Summary

In a live run, the driver would:
1. Dispatch §4.6 prompt to OpenAI, Gemini, and OpenRouter in parallel
2. Collect three diffs/implementations
3. Score each with WEQS
4. Merge the best-scoring implementation
5. Run `make validate` to verify `check_pure_implies_idempotent` and `check_retry_requires_idempotent` pass
6. Emit a section completion event and advance to §4.7

Since this is a dry run, no external model calls were made. The above represents the implementation the ensemble would produce based on spec analysis alone.
