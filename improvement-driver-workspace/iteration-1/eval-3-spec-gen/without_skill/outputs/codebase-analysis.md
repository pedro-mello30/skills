# Codebase Analysis — OS Repo (Spec 0005 derivation)

**Date:** 2026-05-29  
**Repo:** /home/pedro/Projetos/OS  
**Branch:** spec-0003-track-d-timeout  

---

## Current state summary

### Specs landed

| Spec | Status | What it shipped |
|---|---|---|
| 0001 | done | OS Foundation: constitution, maturity ladder, canonical artifact model, AQS framework |
| 0002 | done | L3 Runtime: synchronous executor, audit log, MLflow traces, control_plane authorize |
| 0003 | partial (Tracks A+B+D) | Track A: healing schemas + validation rules. Track B: signal log substrate. Track D: timeout-enforcement module (`enforcement.py`). Tracks C/E/F/G/H not landed. |
| 0004 | draft (§§1-4.1 designed) | Hatchet render target: two-tier execution model, RunnerDecision shape. Not implemented. |

### Python modules in `.os/bin/`

| File | Lines | Role |
|---|---|---|
| `runtime.py` | 574 | Main executor: walk plan, authorize, dispatch, audit |
| `enforcement.py` | 213 | §4.8 timeout enforcement: cooperative + hard (ProcessPoolExecutor) |
| `control_plane.py` | 77 | Authorization: Python if/elif over tool-permissions.yml |
| `audit.py` | 202 | Append-only JSONL audit log writer |
| `signal_log.py` | ~200 | Signal log substrate (Spec 0003 Track B) |
| `observability.py` | — | MLflow trace spans |
| `base_tool.py` | 24 | BaseTool ABC + ToolResult |
| `workflow_loader.py` | — | Load + validate workflow YAML |
| `validate.py` | 80+ | `make validate` checks |
| `artifacts.py` | — | Artifact path resolution |
| `render.py` | — | Render canonical → target |
| `secret_broker.py` | — | Secret brokering |

### Artifacts

- One tool: `static-analyzer` (pure, read-only, timeout 5s, cooperative enforcement)
- One workflow: `code-review` (2 steps: inspect skill → analyze tool)
- One skill: `code-review`

### Test surface

~30 test files covering: audit, base_tool, control_plane, enforcement, runtime (functional/ordering/policy/observability/redaction/taxonomy), signal_log, validate, render, workflow_loader, observability.

---

## Key gaps identified

### Gap 1: Unversioned, unstructured policy (→ Spec 0005)

`control_plane.py` is 77 lines of Python if/elif over three YAML files with no version fields,
no rule IDs, and no structured output in the audit log. The `authorize.decided` event carries
`reason: str` but no `rule_id` or `policy_bundle_hash`. This blocks:
- Policy PR reviews (must read Python)
- Spec 0004 `policy_bundle_hash` in `RunnerDecision` (the field is designed but unimplemented)
- Spec 0003 D24 formal realization (re-check on resume against a *pinned* bundle)
- Art. IV structured audit for authorization decisions

**Proposed spec:** Spec 0005 — Policy-as-Code Engine

### Gap 2: Spec 0003 Tracks C/E/F/G/H not landed

Retry envelope, suspend/resume, signal CLI, determinism check, and acceptance tests from
Spec 0003 were not implemented. Spec 0004 explicitly supersedes C–H (Hatchet supplies
durability instead of a local replay engine). The correct sequencing is:
- Spec 0004 (Hatchet) closes the durability gap
- Spec 0005 (PDL) closes the policy gap
- Spec 0006 (first mutating tool) uses both

### Gap 3: Classification cross-check missing

Workflow plans declare `data_classification: internal` but there is no runtime check that
tool manifests' `data_classification` fields agree. A mismatch is silently ignored. This is
an Art. III hole.

### Gap 4: `make validate` does not check policy file schema

`validate.py` checks tool/skill/workflow/agent/spec schemas but not `policies/*.yml`.
A malformed policy file fails at Python import time, not at `make validate` time.

### Gap 5: No policy test suite

`test_control_plane.py` tests the Python function, not portable policy definitions.
Policy changes cannot be reviewed as data.

---

## AQS-band placement for Spec 0005

AQS band: **1.0–1.5 (L3–L4)**

- Impact: High (closes Art. IV gap for authorization; enables Spec 0004 `policy_bundle_hash`)
- Risk reduction: Medium (policy versioning prevents silent drift)
- Confidence: High (pure data evaluation; no new dependencies)
- Effort: Low–Medium (6 tracks; ~20 tests; no new runtime deps)
- Complexity: Low (PDL is a formalization of existing 77-line Python)
- Dependency risk: Low (yaml + jsonschema already present)

**AQS ≈ 1.35 → L4 band. Sequenced after Spec 0004 (Hatchet render target implements
the RunnerDecision that references `policy_bundle_hash`).**
