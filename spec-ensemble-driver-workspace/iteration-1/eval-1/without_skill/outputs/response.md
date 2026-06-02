# Ensemble Review: Spec 0003 §4.6 Idempotency Declaration

**Date:** 2026-05-29  
**Section reviewed:** `specs/0003-self-healing-runtime/spec.md` §4.6  
**Models invoked:** 3 attempted; 2 succeeded

## Model Coverage

| Model | Provider | Status | Notes |
|---|---|---|---|
| gpt-4o | OpenAI (direct) | FAILED | Quota exceeded on OPENAI_API_KEY |
| google/gemini-2.0-flash-001 | OpenRouter | OK | Response below |
| mistralai/mistral-large | OpenRouter | OK | Response below |
| GEMINI_API_KEY (direct) | Google AI | SKIPPED | Key not set in environment |

---

## Model 1: Gemini 2.0 Flash (via OpenRouter)

**Ranked findings:**

### 1. Missing Definition of Idempotency [CRITICAL]
The spec lacks a formal definition of "idempotent" in system context. The entire section assumes the reader understands what idempotency means, but the spec needs to clarify:
- Whether it applies to external state only or also internal state
- Whether repeated executions must return the same value
- What happens when a first execution fails

**Relevant text:** The entire section assumes the reader understands what "idempotent" means.

**Fix:** Add a definition block at the top of §4.6:
> "Idempotency, in the context of this system, means that executing a tool multiple times has the same observable effect as executing it once. This includes same external state changes and same return value on repeated executions."

---

### 2. Unclear Handling of `audit_write_failure` [HIGH]
Allowing retry on `audit_write_failure` only when `idempotent: true` is problematic because an `audit_write_failure` means the system does not know if the step succeeded.

**Relevant text:** "Steps with `step.closed(status=failed, error_type=audit_write_failure | runtime_internal_error | unknown_outcome)` may be re-attempted ONLY if `idempotent: true`"

**Concern:** If the step did succeed before the audit write failed, re-attempting it could cause duplicate side effects even for a tool declared idempotent. The system has lost ground truth.

**Fix:** Consider never auto-retrying on `audit_write_failure`, or introducing an explicit `retry_on_audit_failure: bool` flag with operator confirmation.

---

### 3. Side Effects During Crash Detection [MEDIUM]
Crash detection does not account for partial side effects that may have occurred before the crash.

**Relevant text:** "A `runtime.py run` invocation whose audit log contains an in-flight `tool.invoked` for a step (no matching `tool.returned`…) is detected at next `run` start as a crashed prior run."

**Concern:** A tool could have partially written to external state before the crash. Resuming from the beginning could compound partial mutations.

**Fix:** Add guidance encouraging transactional or checkpoint-based tool design; document that crash recovery may require manual operator cleanup of partial side effects.

---

### 4. "Last terminal event" is Vague [MEDIUM]
The phrase "last terminal event" is undefined.

**Relevant text:** "replay walks the audit log from `workflow.opened` to last terminal event."

**Fix:** Define explicitly, e.g. "For the purposes of replay, a terminal event is the last `step.closed` event in the audit log."

---

### 5. Implicit Assumption of Audit Log Consistency [LOW]
The section implicitly assumes the audit log is always consistent and reliable. There is no discussion of what happens if the log itself is corrupted or partially written.

---

## Model 2: Mistral Large (via OpenRouter)

**Ranked findings:**

### 1. Ambiguity in Retry Eligibility for Non-Idempotent Failed Steps [CRITICAL]
The spec does not clearly define whether a non-idempotent step with `status=failed` but a non-listed `error_type` (e.g., a business logic failure) can be retried.

**Relevant text:** "Steps with `step.closed(status=failed, error_type=audit_write_failure | runtime_internal_error | unknown_outcome)` may be re-attempted ONLY if `idempotent: true`; otherwise the workflow terminates with `workflow.closed(status=failed, error_type=non_idempotent_resume)`."

**Concern:** The spec is silent on all other `failed` cases. This creates ambiguity:
- Over-retry risk: retrying a non-idempotent step that failed for a deterministic reason could corrupt state.
- Under-retry risk: failing to retry a transient failure could cause unnecessary termination.

**Fix:** Explicitly state: "Steps with `step.closed(status=failed)` are never retried if `idempotent: false`, regardless of `error_type`."

---

### 2. Missing Contextual Definition of Idempotent [CRITICAL]
The spec does not clarify whether `idempotent: true` means (a) deterministic output (pure function) or (b) safe-to-repeat side effects.

**Relevant text:** "`idempotent: bool` # default: false"

**Fix:** Add definition distinguishing output determinism from side-effect safety, with examples (database write with unique key = idempotent; email send = not idempotent).

---

### 3. Crash Recovery Logic Incomplete [HIGH]
When `resume` is called after crash detection, the spec does not specify what happens to the in-flight step itself.

**Relevant text:** "does NOT auto-resume; the operator must explicitly invoke `runtime.py resume <run_id>`"

**Concern:** Is the in-flight step retried only if `idempotent: true`? What is the timeout for "stale" in-flight steps? These are unspecified.

**Fix:** Add rules: in-flight steps on resume follow the same idempotency gating as `failed` steps; introduce a `crash_recovery_timeout` default.

---

### 4. No Guidance for Tools with Mixed/Conditional Idempotency [MEDIUM]
Some tools are idempotent only for certain inputs (e.g., "create user" is idempotent if user already exists but not if it doesn't). The binary `bool` forces a static declaration that may not be accurate.

**Relevant text:** "`idempotent: bool` # default: false"

**Fix:** Document that `idempotent: true` must be safe for all possible inputs. If a tool is only conditionally idempotent, it must be declared `false` with a note in the manifest.

---

## Ensemble Synthesis

Both models agree on two critical issues:

1. **Missing formal definition of idempotency** (both rank critical). The spec needs a precise definition scoped to this system — including whether it covers output determinism, side-effect repeatability, or both.

2. **Crash recovery for in-flight steps is underspecified** (both raise this). The section describes crash detection and defers to explicit operator `resume`, but never states what `resume` does to the in-flight step itself under the idempotency gate. This is an implementation-blocking gap.

Gemini uniquely flags the `audit_write_failure` handling risk (re-attempting a step the system does not know succeeded). Mistral uniquely flags the ambiguity about failed steps with non-listed `error_type`s and the conditional-idempotency problem.

**Priority action list for spec author:**

1. Add a "Definition" subsection at the top of §4.6 (addresses both models' #2).
2. Clarify what `runtime.py resume` does to the in-flight step (both models' crash-recovery finding).
3. Add an explicit rule: non-idempotent steps are never retried on resume, regardless of `error_type`.
4. Address `audit_write_failure` semantics — consider whether this should bypass the idempotency gate.
5. Define "terminal event" for replay.
6. Document that `idempotent: true` must hold for all inputs; conditional idempotency = declare `false`.

---

*Note: OpenAI GPT-4o was attempted but the key was over-quota. GEMINI_API_KEY was not set. Two live calls succeeded via OpenRouter (Gemini 2.0 Flash and Mistral Large).*
