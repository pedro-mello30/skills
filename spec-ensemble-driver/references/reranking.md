# Re-ranking + WEQS-gated refinement

This is the second stage of the pipeline (`scripts/rerank.py`). The first stage
(`weqs_score.py`) is a *pointwise* scorer — it judges each proposal alone. This
stage adds the comparative + generative half that actually lifts spec quality.

## Why a second stage exists

Pointwise scoring has three known weaknesses, all observed in practice:

1. **LLM judges under-discriminate pointwise.** Asked "how clear is this, 0–100?"
   in isolation, a model clusters everything at 80–90. The real signal is
   *relative* ("B is clearer than A because…"), which only a comparative pass
   surfaces.
2. **Heuristics are gameable.** Testability/specificity reward keyword density;
   a verbose, keyword-stuffed proposal can out-score a tighter, better design.
3. **No cross-candidate calibration.** Independent scores aren't on a shared
   scale, so the pointwise argmax can be noise.

## The four steps

1. **Listwise re-rank.** One strong model receives every proposal *and* its WEQS
   dimension breakdown, and returns a comparative ranking + rationale, weighting
   the high-importance dimensions (completeness 0.25, clarity/testability 0.20).

2. **RRF fusion.** The pointwise-WEQS ranking and the listwise ranking are fused
   with **Reciprocal Rank Fusion**: `score(d) = Σ 1/(k + rankᵢ(d))`, `k=60`. RRF
   needs no score calibration — it works purely on rank position, so a noisy
   absolute score can't dominate. The fused max is the **leader**. (This is an
   ensemble-of-rankers, mirroring the ensemble-of-models upstream.)

3. **Critique-revise.** One model produces a single improved candidate from the
   leader, told to (a) fix the leader's two weakest WEQS dimensions and (b) fold
   in the best ideas from the losing proposals, without introducing conflicts.

4. **WEQS-gated adoption.** The revision is re-scored with the same WEQS. It is
   **adopted only if `weqs(revision) > weqs(leader)` AND
   `consistency(revision) ≥ consistency(leader)`.** Otherwise the leader stands.

## Why the gate matters

Pure re-ranking can only reorder existing proposals — it cannot exceed the best
one. The critique-revise step is what raises the ceiling, but generative
refinement is also where "synthesis blends incompatible designs" goes wrong. The
two-part gate neutralizes that:

- The **WEQS strict-improvement** test means a revision that's merely different,
  or worse, is automatically rejected — quality is **monotonic**.
- The **consistency-no-regression** test is the "no constitutional/architectural
  conflict" guard: a revision that gained points by drifting from the spec's
  invariants (lower consistency) is refused even if its weighted total rose.

So refinement can only ever help or no-op; it can't quietly degrade the spec.

## Knobs

- `--no-refine` — Design-1 mode: re-rank + fuse only, no generative step.
- `--rerank-provider` / `--reviser-provider` / `--judge-provider` (+ `-model`) —
  pick which model does each job. Using a different family for the re-ranker than
  the proposers reduces self-preference bias.
- `RRF_K` in the script — fusion constant; rarely needs changing with a small
  candidate pool.

## Widening the candidate pool

Re-ranking's value scales with pool diversity — it can only pick from what's
generated. If you want more upside, generate more candidates before this stage
(e.g. run `ensemble_review.py` twice at different temperatures, or add providers)
and concatenate the `proposals` arrays. More shots on goal → a better leader for
refinement to build on.

## Mock / testing

The stage stays token-free under `--mock-dir` via two fixture kinds:
`rerank_<provider>.json` (listwise verdict) and `revision_<provider>.txt` (the
revised candidate). The judged re-score reuses `judge_<provider>.json`. The
adoption gate is deterministic given the scores, so it is straightforward to
unit-test both the adopt and reject paths (see `evals/`).
