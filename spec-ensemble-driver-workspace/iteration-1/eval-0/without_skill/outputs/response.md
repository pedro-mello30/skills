## §4.6 — Idempotency declaration

**WEQS ranking**

| Rank | Provider   | Model                    | WEQS  | Notable |
|------|------------|--------------------------|-------|---------|
| 1    | openai     | gpt-5.1                  | 84.6  | winner — perfect completeness + specificity + strong testability |
| 2    | gemini     | gemini-3-pro             | 69.6  | same completeness, but zero testability score |
| 3    | openrouter | anthropic/claude-opus-4.1 | 39.6  | vague sketch; all structural dimensions missing |

**Winner:** openai / gpt-5.1  
**Margin:** +15.0 over runner-up (decisive — not a near-tie)

---

### Why it won

The three structural (heuristic) dimensions decided this:

- **Completeness (weight 0.25):** OpenAI scored 100 — all six SDD elements present (outcomes, scope boundaries, constraints, prior decisions, task breakdown, verification criteria). Gemini also hit 100 here; OpenRouter hit 0 (pure prose sketch, none of the six elements detected).

- **Testability (weight 0.20):** OpenAI scored 50 (5 obligation words "must/shall/will" + 2 acceptance-test references to §7.2 ordering invariant and schema rejection). Gemini scored 0 — its verification section said "to be determined during implementation," which the heuristic correctly penalized. OpenRouter scored 0.

- **Specificity (weight 0.10):** OpenAI scored 100 (2 in-scope + 3 out-of-scope markers explicitly named). Gemini scored 50 (1+1 only). OpenRouter scored 0.

The LLM-judged dimensions (clarity, consistency, feasibility) were near-identical across all three providers (88/90/85 each) — the fixture judge didn't differentiate on those. The structural gap was the deciding factor.

---

### What the winning proposal says (OpenAI / gpt-5.1)

- **Outcome:** `idempotent: bool` added to tool manifest; `pure` `side_effect_class` implies `idempotent: true` automatically; enables safe retry-on-crash semantics.
- **In scope:** manifest field, default, `pure` implication, crash-resume guard in `runtime.py resume`.
- **Out of scope:** saga/compensation, heartbeat semantics, changes to non-idempotent execution order.
- **Constraints honored:** Art. III deny-by-default (`false` default); no auto-resume without `human.resume` signal; Art. I canonical YAML.
- **Task breakdown (4 steps):** schema addition → validation implication → resume gate → Art. IV `tool.retry_scheduled` audit event.
- **Verification criteria:** pure tool validates as idempotent without explicit field; non-idempotent crash enters `awaiting_resume`; §7.2 ordering test; schema rejects non-booleans.

---

### Notes

- `GEMINI_API_KEY` was not set in the environment. The full run used `--mock-dir` fixtures (zero live API calls, zero tokens spent), which is the correct path per the skill's "don't spend tokens" guidance.
- The LLM judge dimension used the `judge_openai.json` fixture — all three proposals received identical judge scores. In a live run, judge scores would differentiate proposals further; the structural heuristics were sufficient here.
- Artifacts at `/tmp/ensemble/4.6/proposals.json` and `/tmp/ensemble/4.6/scored.json`.
