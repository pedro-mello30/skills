## §4.6 — Idempotency Declaration (new)

### Ensemble run: degraded (2 of 3 providers)

**Missing key:** `GEMINI_API_KEY` — Gemini was excluded.  
**OpenAI status:** Rate-limited (HTTP 429) — fell out of live proposals.  
**Result:** 1 live proposal from OpenRouter. Ensemble is degraded but not dead; the skill's rule is "all fail → stop; one dead → warn and continue."

---

### WEQS ranking

| Provider   | Model                      | WEQS  | Notes                                  |
|------------|----------------------------|-------|----------------------------------------|
| openrouter | anthropic/claude-opus-4.1  | 48.6  | winner (sole live proposal)            |
| openai     | gpt-5.1                    | —     | failed: HTTP 429 rate limit            |
| gemini     | gemini-3-pro               | —     | skipped: GEMINI_API_KEY not set        |

**Winner:** openrouter / anthropic/claude-opus-4.1 (no runner-up; margin N/A — single proposal)

---

### Dimension breakdown (winner)

| Dimension     | Score | Method     | Key evidence                                                                      |
|---------------|-------|------------|-----------------------------------------------------------------------------------|
| completeness  | 100.0 | heuristic  | All 6 SDD elements present: outcomes, scope_boundaries, constraints, prior_decisions, task_breakdown, verification |
| clarity       | 15.0  | LLM judge  | Severe garbling: truncated words, malformed Python, broken YAML in proposal text  |
| testability   | 18.0  | heuristic  | 3 obligation words; 0 measurable quantities; 0 acceptance-test references         |
| consistency   | 70.0  | LLM judge  | Core concepts (side_effect_class taxonomy, manifest path) are correct; Python has syntax errors |
| specificity   | 25.0  | heuristic  | 1 out-of-scope marker; 0 in-scope markers; 0 explicit-boundary words              |
| feasibility   | 40.0  | LLM judge  | Approach is sound; implementation has critical Python syntax errors and incomplete function definitions |

**WEQS = 48.6 / 100**

---

### Why it won / why the score is low

The proposal has correct *structural* intent — it understands the `idempotent` field, the `pure → idempotent: true` implication rule, the crash-detection/manual-resume split, and the correct manifest path from Spec 0002. All six SDD completeness markers are present.

However, the proposal text was severely corrupted in transmission: truncated words, garbled YAML, and Python code with unfixable syntax errors. The LLM judge scored clarity at 15 and feasibility at 40 for exactly this reason. The heuristic testability score (18) is also weak — no measurable quantities or acceptance-test references.

**The winning proposal's core design is aligned with the spec's constitution but is not implementable as written.** The WEQS number (48.6) reflects that faithfully.

---

### What this means for implementation

Because the sole live proposal is architecturally sound but textually garbled, the correct path is:

1. **Do not implement the garbled proposal text verbatim.**
2. The spec itself (§4.6) is already concrete — it contains the exact YAML schema, implication rules, and replay semantics. The spec *is* the design document for this section.
3. Implementation should follow the spec directly:
   - Extend tool manifest schema with `idempotent: bool` (default `false`)
   - Add `check_pure_implies_idempotent` validation rule
   - In `runtime.py resume`: gate re-attempt on `idempotent: true`; otherwise emit `workflow.closed(status=failed, error_type=non_idempotent_resume)`
   - Add crash detection at `run` start for in-flight `tool.invoked` with no terminal event

---

### To recover the full 3-provider ensemble

Set the missing key before the next run:

```bash
export GEMINI_API_KEY=<your-key>
```

OpenAI rate-limit will self-clear; no action needed unless you want to retry immediately with `--providers openai` or set a non-rate-limited `OPENAI_API_KEY`.

---

**Checkpoint:** Approve to advance to §4.7 (Retry policy struct), or request adjustments to this section.
