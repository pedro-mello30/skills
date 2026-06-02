# IQS — Improvement Quality Score

IQS prioritizes improvement candidates with a transparent, reproducible formula
so the ranking is auditable instead of a gut call. You supply the judgment (the
six per-candidate estimates); `scripts/score_improvements.py` supplies the
arithmetic. This mirrors how spec-ensemble-driver uses WEQS for proposals.

## The six dimensions

Each candidate is rated on six dimensions. Three are **benefits** (more is
better), two are **costs** (more is worse), one is a **confidence multiplier**.

| Dimension    | Range    | Kind       | What it captures |
|--------------|----------|------------|------------------|
| `impact`     | 0–10     | benefit    | Value delivered if shipped. A correctness/safety fix or an unblocked roadmap item scores high; a cosmetic tidy scores low. |
| `reach`      | 0–10     | benefit    | How much of the system or how many users/flows it touches. A core seam used everywhere is high; an isolated leaf is low. |
| `alignment`  | 0–10     | benefit    | Fit with the project's constitution and spec roadmap. Closing a stated-but-unguarded invariant is high; a tangent is low. |
| `effort`     | 0–10     | **cost**   | Work to build and verify. A multi-file refactor with new tests is high; a doc fix is low. |
| `risk`       | 0–10     | **cost**   | Chance of regression, unknowns, or blast radius if wrong. Touching durable-execution semantics is high; adding a doc is low. |
| `confidence` | 0.0–1.0  | multiplier | How sure you are about the five estimates above. Speculative ideas get honestly discounted. |

## The formula

```
raw  = wI*impact + wR*reach + wA*alignment  -  wE*effort - wK*risk
norm = (raw - raw_min) / (raw_max - raw_min) * 100      # 0..100
IQS  = round(confidence * norm, 1)                       # 0..100
```

`raw_min`/`raw_max` are the theoretical bounds given the weights (all costs maxed
vs all benefits maxed), so a candidate's IQS doesn't shift just because the batch
around it changes — scores are comparable across runs.

Default weights (override with `--w-impact`, `--w-reach`, `--w-alignment`,
`--w-effort`, `--w-risk`):

| Weight       | Default |
|--------------|---------|
| impact       | 3.0     |
| reach        | 1.5     |
| alignment    | 2.0     |
| effort       | 2.0     |
| risk         | 1.5     |

Impact and alignment dominate by design: this is an SDD codebase where shipping
the *right, roadmap-aligned* change matters more than shipping the cheapest one.
Tune weights if a particular cycle has different priorities (e.g. raise `effort`
weight when the user explicitly wants quick wins only) — but say so when you do,
since changing weights changes the ranking.

## Estimating well

- **Anchor on evidence, not optimism.** Every estimate should trace to something
  you saw in the repo — a file, a missing test, a constitution clause. If you
  can't point at why `impact` is 8, it isn't 8.
- **Costs are not the enemy.** A high-effort, high-impact change can still win;
  the formula just makes sure it has to clear a higher bar than a cheap one.
- **Use confidence honestly.** A 0.3 on a bold idea is not a demotion — it's
  truth-in-advertising. If the user wants to bet on it anyway, that's their call
  at the checkpoint; the score just made the uncertainty visible.

## Input shape

`scripts/score_improvements.py --in candidates.json --out ranked.json`

```json
[
  {
    "title": "Enforce determinism AST check",
    "why": "Spec 0003 names this invariant but nothing guards it",
    "impact": 8, "reach": 6, "alignment": 9,
    "effort": 3, "risk": 2, "confidence": 0.9
  }
]
```

The script validates ranges, fails loudly with the offending candidate's title if
a field is missing or out of range, sorts by IQS descending, writes `ranked.json`
(with the weights used, for auditability), and prints a markdown table to stdout.
