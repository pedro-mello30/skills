## §4.6 — Idempotency declaration

**WEQS ranking**

| Rank | Provider   | Model                      | WEQS  | Notable |
|------|------------|----------------------------|-------|---------|
| 1    | openai     | gpt-5.1                    | 84.6  | winner — perfect completeness + specificity, highest testability |
| 2    | gemini     | gemini-3-pro               | 69.6  | perfect completeness but zero testability (no obligation words, no measurable quantities) |
| 3    | openrouter | anthropic/claude-opus-4.1  | 39.6  | all six SDD structural elements MISSING; fully informal sketch |

**Winner:** openai / gpt-5.1 (margin +15.0 over runner-up — decisive, not a near-tie)

**Why it won:**
The openai proposal is the only one to score above zero on testability (50/100 — 5 obligation words, 2 explicit §7.x acceptance references) and it is the only one that hits full marks on both completeness (all 6 SDD elements present) and specificity (2 in-scope markers, 3 out-of-scope markers). Testability weight is 0.20 and completeness is 0.25 — together they account for 45 % of the score. Gemini matched completeness but collapsed to 0 on testability because it deferred verification entirely to "to be determined during implementation." OpenRouter submitted a five-line informal paragraph that triggered no structural signals at all; its only non-zero scores came from the LLM judge dimensions (clarity/consistency/feasibility all shared the same fixture scores as the other proposals), which are not enough to overcome zeroes across all three heuristic dimensions.

The three LLM-judged dimensions (clarity 88, consistency 90, feasibility 85) were identical across all three proposals — this is an artifact of mock mode sharing a single `judge_openai.json` fixture. In a live run those scores would diverge. The structural heuristics are the differentiating signal here, and they clearly separate the proposals.

**Dimension breakdown**

| Dimension    | Weight | openai | gemini | openrouter |
|--------------|--------|--------|--------|------------|
| completeness | 0.25   | 100    | 100    | 0          |
| clarity      | 0.20   | 88     | 88     | 88         |
| testability  | 0.20   | 50     | 0      | 0          |
| consistency  | 0.15   | 90     | 90     | 90         |
| specificity  | 0.10   | 100    | 50     | 0          |
| feasibility  | 0.10   | 85     | 85     | 85         |
| **WEQS**     |        | **84.6**| **69.6**| **39.6** |

**Checkpoint**

The winning proposal maps cleanly onto the spec's §4.6 requirements:
- `idempotent: bool`, default `false` (Art. III deny-by-default — D20)
- `pure` implies `idempotent: true`; `pure + idempotent: false` fails `make validate` (`check_pure_implies_idempotent`)
- Non-idempotent crash → no auto-resume; requires explicit `human.resume` signal
- Every retry is preceded by `tool.retry_scheduled` (Art. IV)
- Four concrete tasks mapped to named files (`tool.schema.json`, validation, `runtime.py`)
- Two verification criteria that reference §7.2 ordering tests

No constitutional conflicts found. Ready to implement.

Approve to advance to §4.7 (Retry policy struct), or tell me what to adjust.
