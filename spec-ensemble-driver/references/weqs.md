# WEQS — Weighted Ensemble Quality Score

WEQS scores a single proposal against a spec section. It is a weighted average of
six SDD quality dimensions, each on a 0–100 scale, weights summing to 1.0:

```
SpecScore = Σ wᵢ · metricᵢ        (Σ wᵢ = 1)
```

| Dimension     | Weight | What it measures                                                                 | Scored by |
|---------------|--------|----------------------------------------------------------------------------------|-----------|
| Completeness  | 0.25   | All 6 SDD elements present: outcomes, scope boundaries, constraints, prior decisions, task breakdown, verification criteria | heuristic |
| Clarity       | 0.20   | Unambiguous language, no TBDs, consistent terminology                            | LLM judge |
| Testability   | 0.20   | Verification criteria are explicit and measurable                                | heuristic |
| Consistency   | 0.15   | No conflicts/duplicates; aligned with architecture                               | LLM judge |
| Specificity   | 0.10   | Clear in-scope / out-of-scope boundaries                                          | heuristic |
| Feasibility   | 0.10   | Implementable within known constraints                                            | LLM judge |

## Why hybrid

The three **structural** dimensions (completeness, testability, specificity) are
things you can detect by inspecting the text — is the verification section there?
are scope boundaries stated? how many measurable quantities appear? Heuristics
make these deterministic, free, and explainable, and they can't be gamed by a
model that "sounds confident."

The three **judgment** dimensions (clarity, consistency, feasibility) need a
reader's sense of whether the prose actually hangs together and whether the plan
is realistic. A model judge handles those, returning a score plus a one-line
rationale and a concrete piece of evidence (a quote or observation).

## Reading a score

Every dimension in `scored.json` carries `{score, rationale, evidence}`. The
heuristic dimensions list the specific signals found (e.g. "MISSING: verification",
"3 explicit test/acceptance references"). The judged dimensions carry the judge's
quote. So a WEQS number is always traceable to *why* — never accept the ranking
without skimming the evidence, especially when the margin between the top two
proposals is small.

## Heuristic details (so the numbers aren't a black box)

- **Completeness** = (SDD elements detected / 6) × 100, via keyword/structure
  patterns for each of the six elements.
- **Testability** = capped sum of obligation words (must/shall/verify/assert),
  measurable quantities (numbers with units like ms, %, events), and explicit
  test/acceptance references (e.g. `§7`).
- **Specificity** = capped sum of in-scope markers, out-of-scope / non-goal
  markers, and explicit-boundary words (only, never, exactly).

These are intentionally simple. If they prove too crude on real proposals, tune
the patterns/weights in `scripts/weqs_score.py` — that's expected iteration, not
a redesign.

## Tuning weights

Weights live in `WEIGHTS` in `scripts/weqs_score.py`. They must sum to 1.0. The
defaults above follow SDD best practice (completeness dominates because an
incomplete spec section is the most expensive failure), but a project that, say,
cares most about testability can reweight — just keep the sum at 1.0.
