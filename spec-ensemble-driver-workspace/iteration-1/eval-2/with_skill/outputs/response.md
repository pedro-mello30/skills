## §4.6 — Idempotency declaration

**WEQS ranking**
| Provider   | Model                      | WEQS  | Notable |
|------------|----------------------------|-------|---------|
| openai     | gpt-5.1                    | 84.6  | winner — perfect completeness + specificity, strong judge scores |
| gemini     | gemini-3-pro               | 69.6  | complete structure, but zero testability score (no obligation words/measurements) |
| openrouter | anthropic/claude-opus-4.1  | 39.6  | vague prose only — missing all 6 SDD elements heuristically |

**Winner:** openai (margin +15.0 over runner-up — decisive, not a near-tie)

**Why it won:** It hit all six SDD structural elements (completeness = 100) and all three specificity markers (explicit in-scope/out-of-scope blocks), while the judge awarded 88/90/85 on clarity/consistency/feasibility for its crisp Art. III deny-by-default framing and four named implementation steps. Gemini matched on completeness but scored 0 on testability — no obligation language and no quantitative verification criteria. OpenRouter delivered only vague paragraph prose.

**Implementation status — §4.6 is already fully implemented** across Tracks A and B (already committed):

1. **`tool.schema.json`** — `idempotent: boolean, default: false` added with the Art. III deny-by-default rationale in the description field.

2. **`validate.py` — `check_pure_implies_idempotent`** — Rule 1 in `check_healing_rules()`: any tool manifest with `side_effect_class: pure` and an explicit `idempotent: false` is rejected. The `_resolved_idempotent()` helper also applies the implication transparently when the field is omitted.

3. **`validate.py` — `check_retry_requires_idempotent`** — Rule 2 in `check_healing_rules()`: any tool with `retry_policy.max_attempts > 1` and no idempotency (either declared or implied by `pure`) is rejected.

4. **`static-analyzer/manifest.yml`** — Migration complete. The tool has `side_effect_class: pure`; `idempotent: true` is implied automatically. A comment records this explicitly. `timeout_ms`, `step_deadline_ms`, and `enforcement_class` were also added as required by §6.4.

5. **`signal_log.py`** — Track B substrate for the crash-resume guard is in place. The runtime's `resume` subcommand (Track E) will use `_resolved_idempotent()` when checking whether a mid-tool crash allows re-attempt.

`make validate` passes clean (all schemas, artifacts, healing rules, runtime rules).

**Pending:** The §4.6 crash-resume guard — the check in `runtime.py resume` that refuses to re-attempt a non-idempotent tool that has an orphaned `tool.invoked` — is part of Track E (suspend/resume + signals). §4.6 has seeded the schema, the validation rules, and the manifest migration; Track E wires it into the executor.

Approve to advance to §4.7 (Retry policy struct), or tell me what to adjust.
