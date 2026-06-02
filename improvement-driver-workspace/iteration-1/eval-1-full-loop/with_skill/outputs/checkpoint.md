## Improvement candidates (ranked by IQS)

8 candidates surveyed across: constitution/spec drift, tech debt in code, test/verification gaps, ergonomics, and recent churn (git log hotspots).

| IQS  | Title                                                            | Why it matters                                                                                      | Effort/Risk |
|------|------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|-------------|
| 73.1 | Wire enforcement.py into runtime.py _dispatch (Track D gap)     | enforcement.py is fully tested in isolation but runtime.py _dispatch still calls tool.run() directly — all tools run with no timeout in production despite Track D landing | low / low   |
| 66.2 | Implement check_workflow_determinism AST walk (Track F stub)     | validate.py Rule 6 is a no-op stub; determinism sub-invariant (Spec 0003 §3) is unguarded; Temporal-OSS-swap promise is unenforceable | med / low   |
| 60.8 | Add 'attempt' field to audit events (§5.2 schema migration)      | Spec 0003 §5.2 requires attempt:int on audit events; audit.py still writes Spec 0002 schema; per-attempt tracing is broken and R11 is unverifiable | low / low   |
| 59.4 | Land Spec 0003 Track G acceptance tests                          | T26–T33 specify ~45 acceptance tests for the durable-execution layer; zero exist for F1–F6, O7–O13, P5–P7 criterion rows | med / low   |
| 58.6 | Implement Spec 0003 Track C: retry envelope in runtime.py        | No attempt loop; tools get zero retries; retry_policy fields are schema-present but never consulted; tool.retry_scheduled/refused events never emitted | high / med  |
| 55.1 | Add Makefile resume/signal targets (Track H)                     | Track H Makefile targets specified in T34-T36 but absent; no ergonomic operator path to suspend/resume | low / low   |
| 49.3 | Implement runtime.py resume + signal subcommands (Track E CLI)   | signal_log.py substrate is tested (334-line suite) but runtime.py has only one subcommand (run); signal log is dead infrastructure with no consumer | high / med  |
| 46.8 | Add second workflow with multi-step DAG                          | Only one 2-step linear workflow; no coverage of depends_on branching or skipped-by-dep; gap matters before Spec 0004 adds Hatchet multi-step dispatch | med / low   |

**Weights used:** impact×3.0, reach×1.5, alignment×2.0, effort×2.0(cost), risk×1.5(cost). Defaults from scoring.md — not tuned for this cycle.

---

**Top pick by score: Wire enforcement.py into runtime.py _dispatch (IQS 73.1)**

This is the narrowest, highest-confidence improvement in the batch. Track D (enforcement.py) already shipped and is fully tested in isolation with a 315-line test suite. But runtime.py's `_dispatch` method still calls `tool.run()` directly — the timeout enforcement module is never invoked in production. This means:
- All tools run with no timeout regardless of their `timeout_ms` / `enforcement_class` manifest fields.
- The cooperative cancel API (`BaseTool.runtime.cancel_requested()`) is never wired up.
- The hard-enforcement ProcessPoolExecutor path (the only real mechanism for `mode: strict`) is dead code.

The fix is a small, well-scoped integration edit to `RuntimeExecutor._dispatch` (and/or `_run_step`) to call `run_with_enforcement(tool, inputs, ...)` instead of `tool.run(inputs)`, reading `timeout_ms` and `enforcement_class` from the tool manifest. The existing test fixtures (slow_hard_tool.py, fast_hard_tool.py, crashing_hard_tool.py) already provide everything needed to write integration-level tests.

---

Want me to scaffold this into a spec, pick a different candidate, or combine a few?

(Score ranks them; you decide what we build. If you'd prefer to start with Track C or Track G — the retry envelope and acceptance tests — those are the next two on strategic grounds even though they score lower due to effort.)

---

## What the next checkpoint asks

After you confirm which candidate to pursue, I will:

1. Read the highest-numbered existing spec (currently `0003-self-healing-runtime`) to mirror its format exactly.
2. Allocate spec number **0005** (0004 is the Hatchet render target, already drafted).
3. Create `specs/0005-<slug>/spec.md` with:
   - Section skeleton matching the OS house format: Problem, Goals/Non-goals, Constitutional alignment, Architecture (broken into numbered §4.x subsections — these become the ensemble's work units), Testing/verification, Decisions.
   - One-to-three-line intent under each heading, design content kept thin for the ensemble to fill.
4. Show you the heading outline and stop at **Checkpoint 2** — confirm the spec shape before the ensemble loop starts.

At Checkpoint 2 I will also confirm whether OPENAI_API_KEY, GEMINI_API_KEY, and OPENROUTER_API_KEY are configured, since Phase 3 (spec-ensemble-driver) needs them.
