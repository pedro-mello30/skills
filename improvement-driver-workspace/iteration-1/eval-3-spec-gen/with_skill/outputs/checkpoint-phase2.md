# Phase 2 Checkpoint — Spec 0005 Outline

I've scaffolded the spec at:

```
/home/pedro/Projetos/OS/specs/0005-workflow-determinism-guard/spec.md
```

## Heading outline with intents

### § Problem (§1)
Explains that Spec 0003 §3 names a determinism sub-invariant, Spec 0003 §6.5 names
the enforcement rule, and `validate.py:604` is an explicit stub that always passes.
Any forbidden call today silently passes `make validate`. The OSS-swap promise is
unfalsifiable without this check.

### § Goals / Non-goals (§2)
Goals: replace the stub with a real AST check, add `_WORKFLOW_SIDE_FUNCTIONS` and
`_ALLOWED_NONDETERMINISTIC_CALLS` constants to `runtime.py`, ship five test cases.
Non-goals: no Temporal SDK integration, no dynamic analysis, no CI gate change.

### § Constitutional alignment (§3)
Maps to Art. I (constants in runtime.py as SoT), Art. II (validator is read-only),
Art. III (closed deny list, allow-listed exceptions), Art. IV (no side-effects),
Art. V (L2→L3 substrate, not a promotion claim).

### §4.1 Marker constants in `runtime.py`
_What this section must decide:_ the exact names and types of `_WORKFLOW_SIDE_FUNCTIONS`
and `_ALLOWED_NONDETERMINISTIC_CALLS` — which functions in the current executor body
constitute the "workflow-side" boundary, and which non-deterministic calls are
acceptable (e.g. `time.monotonic` for duration measurement).

### §4.2 Forbidden-call taxonomy (closed list)
_What this section must decide:_ the complete closed list of dotted symbols that are
unconditionally forbidden, including how wildcard patterns (`random.*`, `secrets.*`)
are matched in the AST. Spec 0003 T24 provides the minimum list; the ensemble may
extend it with justification.

### §4.3 AST walker implementation
_What this section must decide:_ the algorithm for resolving `ast.Call` nodes to
dotted names under all import forms (direct attribute access, `from X import Y`,
local aliasing, nested function defs), and how violations are formatted for the
`failures` list. This is the highest-complexity section; the ensemble models will
likely diverge most here.

### §4.4 Integration into `validate.py` Rule 6
_What this section must decide:_ how the walker is wired into the existing
`validate_healing(root)` function — specifically whether to parse `runtime.py`
once and pass the AST around, or parse lazily per rule, and how to locate
`runtime.py` from `root`.

### §4.5 Test cases (`test_validate_healing.py`)
_What this section must decide:_ the exact synthetic source strings and assertion
patterns for the five cases from Spec 0003 T25, plus whether to use
`tmp_path`-backed file writes or `ast.parse` on string literals directly.

### § Testing / verification (§7)
Green `make validate` and `make test` before and after the change; regression guard
on real `runtime.py`; stub comment removed.

---

## Confirmation questions before Phase 3

1. **Section breakdown:** do the five `§4.x` subsections map cleanly to
   single-purpose ensemble work units? (If §4.3 feels too large, it could split
   into "resolver" and "walker" sub-sub-sections — but one ensemble cycle is
   likely sufficient given the focused scope.)

2. **Problem framing:** does this match what you approved at Phase 1 (Track F stub
   replacement), or should the scope shift (e.g. also wiring enforcement.py into
   `_dispatch`, which scored second in the revised candidates)?

3. **Ensemble keys:** confirm `OPENAI_API_KEY`, `GEMINI_API_KEY`, and
   `OPENROUTER_API_KEY` are set in `.env` before proceeding to Phase 3.

**Approve this spec outline to start the ensemble loop on §4.1, or adjust the
sections first?**

---

## Phase 3 handoff (when approved)

When you approve, I will invoke the **spec-ensemble-driver** skill, pointing it at:

```
specs/0005-workflow-determinism-guard/spec.md
```

starting from **§4.1** (the first Architecture subsection). The ensemble will:

1. Fan the §4.1 design prompt out to OpenAI, Gemini, and OpenRouter.
2. Score each proposal with WEQS (six SDD dimensions).
3. Present the ranked proposals for your approval.
4. Implement the winning proposal in `runtime.py`.
5. Checkpoint before moving to §4.2.

After all sections are implemented, a final pass confirms the Goals (§2) are met,
tests pass, and summarises what shipped against the IQS rationale (Track F stub →
real AST guard, seam-OSS-later promise now enforceable).
