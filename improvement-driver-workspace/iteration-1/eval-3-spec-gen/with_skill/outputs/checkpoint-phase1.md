# Phase 1 Checkpoint — Improvement Candidates (ranked by IQS)

_Repo surveyed: `/home/pedro/Projetos/OS`_
_Score formula: IQS (impact×3.0 + reach×1.5 + alignment×2.0 − effort×2.0 − risk×1.5) × confidence, normalised 0–100_

## Ranked table

| IQS  | Title                                                                     | Why it matters                                                                                             | Effort / Risk | Conf |
|------|---------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|---------------|------|
| 67.5 | **Implement Track F: `check_workflow_determinism` AST validator**         | Spec 0003 §3 names a determinism sub-invariant; validate.py Rule 6 is a stub that always passes. The seam-OSS-later promise (Temporal swap) depends on this being enforced at validate time. | med / low  | 0.90 |
| 56.9 | Implement Spec 0003 Tracks C–E: retry envelope, timeout wiring, suspend/resume | Tracks A, B, D landed; retry loop, suspend/resume, and 45 acceptance tests are entirely missing. Runtime still hangs indefinitely on transient failures. | high / med | 0.85 |
| 55.1 | Add Makefile resume/signal targets (Spec 0003 Track H)                   | Spec 0003 T34–T36 defines `make runtime-resume / runtime-signal`; none exist. Operators can't exercise suspend/resume without hand-crafting CLI calls. | low / low | 0.95 |
| 49.5 | Unblock `runner_class` by wiring `RunnerDecision` into control_plane (Spec 0004 §4.4) | validate.py Rule 3 hard-blocks any non-local runner. Spec 0004 is fully drafted but zero code exists: no `RunnerDecision`, no `select_runner`, no envelope classification. | high / med | 0.75 |
| 48.4 | Lift skill and workflow artifacts to maturity L2 (golden + safety tests) | `code-review` skill and workflow sit at `maturity: 1`; no golden or safety tests exist for them. | med / low | 0.80 |
| 45.2 | Add a second workflow to prove generic interpreter handles non-trivial DAGs | Only one workflow exists (two-step linear DAG). Fan-out, parallel steps, and multi-tool coverage are absent. | med / low | 0.80 |
| 40.6 | Promote artifacts to L3: add observability traces to skill and workflow artifacts | Skill layer above the audit log is trace-blind; no traces/costs/policy decisions emitted. | med / low | 0.70 |

## Top pick by score: **Implement Track F — `check_workflow_determinism` AST validator** (IQS 67.5)

**Rationale for the score:** High impact (8) because the seam-OSS-later promise in Spec 0003 §3 ("Determinism sub-invariant") is literally unfalsifiable without this check — the invariant is stated in prose but not enforced in code. High alignment (9) because the spec explicitly names the rule (`check_workflow_determinism`, §6.5 Track F T24–T25) and the validate.py stub is a deliberate gap waiting to be filled. Medium effort (4) and low risk (2) because it is self-contained: parse `runtime.py` with `ast.parse`, walk a closed list of workflow-side functions, reject a closed list of non-deterministic calls. High confidence (0.9) because evidence is direct: `validate.py:604` contains the explicit stub comment.

Want me to scaffold this into Spec 0005, pick a different candidate, or combine a few?
(Score ranks them; you decide what we build.)
