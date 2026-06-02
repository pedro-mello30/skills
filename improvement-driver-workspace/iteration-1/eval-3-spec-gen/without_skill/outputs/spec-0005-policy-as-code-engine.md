# Spec 0005 — Policy-as-Code Engine (L3→L4 gate)

**Status:** draft  
**Constitution:** v1  
**Owner:** pedro  
**Targets maturity:** L4 capability (policy-as-code engine, governed enforcement)  
**Method:** Spec-Driven Development (SDD)  
**Date:** 2026-05-29  

> Emerges from codebase analysis of Specs 0001–0004. Addresses the gap between
> the current declarative-YAML policy model (`policies/*.yml` read by Python) and
> the constitution's Art. III/Art. IV requirement for a governed, auditable
> policy-decision layer. Replaces ad-hoc Python if/elif branches in
> `control_plane.py` with a composable, schema-validated, evaluatable rule engine.

---

## 1. Problem

The current control plane (`/.os/bin/control_plane.py`, 77 lines) is a
**hand-coded Python if/elif decision tree** over three YAML files:
`tool-permissions.yml`, `data-classification.yml`, `model-routing.yml`. This
works for a single actor (pedro) and two tools, but it fails the L4 bar:

1. **No policy versioning.** `tool-permissions.yml` has no `version` field; a
   policy change is invisible to the audit log. Spec 0003 §4.3 says
   "authorization re-check on resume," but the policy bundle being re-checked is
   unversioned — there is no way to detect a change or to pin which policy version
   authorized a given run.

2. **No structured policy decisions in the audit log.** `authorize.requested` and
   `authorize.decided` (Spec 0002 §5.2) carry `reason: str` but no structured
   policy-rule IDs. Post-hoc audit of *why* a step was denied requires reading
   Python source.

3. **No test surface for policy changes.** There are `test_control_plane.py` tests
   but they test the Python function, not a portable policy definition. A policy
   PR cannot be reviewed without understanding the Python dispatch.

4. **No capabilities beyond the two declared in tool-permissions.yml.** Adding a
   new tool requires editing Python and YAML together, with no schema enforcement
   on the YAML.

5. **No fine-grained approval-gate rules.** `requires_approval` is a binary in
   the current grant schema; there is no way to condition approval on classification
   or time-of-day without editing Python.

6. **Classification ceiling is silently inherited.** Data classification for a run
   is passed in as a string by the caller — no validation that the value conforms
   to `data-classification.yml`, no cross-check that the tool's declared
   `data_classification` field matches what the caller asserts.

The AQS ladder places "policy-as-code engine" in the **1.0–1.5 L3–L4 band**.
Spec 0003/0004 pushed the platform to L3 capability (hybrid dispatch, audit traces,
Hatchet render target). This spec closes the remaining L4 gate: **governed,
evaluatable, auditable policy with versioned bundles and structured PDP output.**

---

## 2. Goals / Non-goals

**Goals**

- A **Policy Definition Language (PDL)** — a canonical YAML schema for policy
  rules (capabilities, grants, approval gates, classification constraints,
  hard-deny rules). Each rule is a named, versioned entity with a deterministic
  `rule_id`.
- A **Policy Decision Point (PDP)** — a Python module `/.os/bin/pdp.py` that
  evaluates a request `(actor, tool, data_classification)` against a versioned
  policy bundle and returns a `PolicyDecision` struct with:
  - `allowed: bool`
  - `requires_approval: bool`
  - `rule_id: str` — the winning rule (for audit)
  - `policy_bundle_hash: str` — sha256 of the evaluated bundle (for audit/pin)
  - `reason: str` — human-readable (redacted in logs per Art. IV)
- **Versioned policy bundles.** `policies/bundle.yml` pins the versions of all
  policy files in the active bundle. `policy_bundle_hash` is sha256 of the
  serialized bundle manifest. Every `authorize.decided` audit event carries
  `policy_bundle_hash` and `rule_id`.
- **Schema enforcement on all policy files.** `make validate` checks every
  `policies/*.yml` against `schemas/policy.schema.json`. Policy PRs that break
  schema fail CI without touching Python.
- **Policy tests.** A `policies/tests/` directory with declarative YAML test
  cases (`actor`, `tool`, `classification`, `expected_outcome`). `make policy-test`
  runs them against the PDP; policy PRs are gated by this target.
- **Backward compatibility.** The existing `control_plane.authorize()` signature
  is preserved as a shim that delegates to `pdp.evaluate()`. No call-site changes
  in `runtime.py`, `hatchet_worker.py`, or tests.
- **Structured audit extension.** `authorize.decided` gains `rule_id` and
  `policy_bundle_hash` fields. Spec 0002 golden tests treat these as optional for
  backward compatibility; new tests require them.
- **Classification cross-check.** At run start, the executor cross-checks the
  caller-supplied `data_classification` against the tool manifest's declared
  `data_classification` field. Mismatch → `classification_mismatch` error before
  any authorization.
- **`make policy-diff` target.** Shows which rules change between two bundle
  versions, formatted for PR review.

**Non-goals (YAGNI)**

- **No Rego / OPA.** The OS is a personal L2→L4 system. A full Rego engine is
  L5-band complexity with a heavy dependency. The PDL is a YAML dialect with
  deterministic Python evaluation; it can be replaced with OPA later.
- **No multi-principal / multi-org policy.** Single-actor (pedro). Multi-tenant
  is L5.
- **No runtime policy reload without restart.** Policy changes take effect on the
  next `runtime.py run`. A running workflow sees the pinned policy bundle it was
  authorized against (Spec 0003 D24 preserved).
- **No UI for policy editing.** Policies are edited as YAML files; `make validate`
  and `make policy-test` are the review gates.
- **No policy templating / inheritance.** Each rule is self-contained. DRY via
  YAML anchors if needed.
- **No cryptographic policy signing.** Bundle hash is integrity, not authenticity.
  Signing is L5.

---

## 3. Constitutional alignment

| Article | Alignment |
|---|---|
| **I — Canonical = SoT** | Policy rules are YAML under `policies/`; `pdp.py` evaluates them without code-as-IR. No policy is hard-coded in Python; the Python PDP is a pure evaluator of the canonical form. |
| **II — Adapters decide nothing** | The `control_plane.py` shim is an adapter; it translates the `authorize()` call signature to `pdp.evaluate()` and back. It adds no policy logic. |
| **III — Deny by default** | The PDL's default evaluation result is `Decision(allowed=False)`. A missing rule, a missing grant, or a schema-invalid policy file all produce denial, not a pass. Classification cross-check fails closed. |
| **IV — Every side-effect is accountable** | Every `authorize.decided` event now carries `rule_id` + `policy_bundle_hash`. The audit log is self-sufficient to reconstruct *which rule, in which policy version*, authorized a given step. |
| **V — Maturity-bound** | Delivers the L4 "policy-as-code engine" capability without claiming full L4 system promotion (approval gates, signed amendments, and per-artifact promotion gates remain). |
| **VI — Hybrid execution** | The PDP is invoked on both the local tier (in `_run_step`) and the Hatchet worker tier (in-task, against the pinned `policy_bundle_hash`). The worker's classification cross-check uses the bundle hash to verify the caller's assertion. |

---

## 4. Architecture

### 4.1 Policy Definition Language (PDL)

The PDL replaces the implicit schema of `tool-permissions.yml` with an explicit,
schema-validated, versioned format. All existing policy files are migrated.

**Bundle manifest** (`policies/bundle.yml`):
```yaml
version: "0.1.0"           # semver; bumped on any policy file change
effective_date: "2026-05-29"
files:
  tool_permissions: { path: "tool-permissions.yml", sha256: "<hash>" }
  data_classification: { path: "data-classification.yml", sha256: "<hash>" }
  model_routing: { path: "model-routing.yml", sha256: "<hash>" }
```

**Tool permissions schema additions** (backward-compatible extension of current format):
```yaml
version: "0.1.0"
capabilities:
  <capability_id>:          # e.g. "tool:read", "tool:write", "model:call"
    tools: [<tool_id>, ...]
    description: string
grants:
  - id: "grant-pedro-internal"   # NEW: named, deterministic rule_id
    actor: "*"                    # glob (existing)
    allow: [<capability_id>, ...]
    classification_max: "internal"
    requires_approval: []         # list of capability_ids requiring approval
    conditions: []                # NEW: optional condition predicates (v1: empty)
deny_always:
  - id: "deny-regulated-local"   # NEW: named
    tool: "*"
    if_classification_in: [regulated]
```

Every rule has an `id` field. The `rule_id` in `PolicyDecision` is `<file_version>/<rule_id>`.

### 4.2 Policy Decision Point (`pdp.py`)

```python
@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    rule_id: str              # e.g. "tool-permissions@0.1.0/grant-pedro-internal"
    policy_bundle_hash: str   # sha256 of serialized bundle.yml + referenced file hashes
    reason: str               # human-readable; NOT persisted in audit (only reason_digest)

def evaluate(
    actor: str,
    tool: str,
    data_classification: str,
    *,
    bundle_path: Path | None = None,
) -> PolicyDecision:
    """Evaluate a request against the active policy bundle.
    Returns PolicyDecision(allowed=False) on any error.
    """
```

Evaluation order (identical to current `control_plane.py` logic, but now driven by data):
1. Load and validate bundle manifest; compute `policy_bundle_hash`.
2. Validate `data_classification` is a known classification level.
3. Evaluate `deny_always` rules in order; first match → `allowed=False, rule_id=<deny_id>`.
4. Resolve capability for `tool`; unknown tool → `allowed=False, rule_id="__unknown_tool"`.
5. Find first `grant` whose `actor` glob matches; no match → `allowed=False, rule_id="__no_grant"`.
6. Check `allow` list; capability not granted → `allowed=False, rule_id="__capability_not_granted"`.
7. Check `classification_max` ceiling; exceeded → `allowed=False, rule_id="__classification_ceiling"`.
8. Check `requires_approval`; → `allowed=True, requires_approval=True, rule_id=<grant_id>`.
9. Default pass → `allowed=True, requires_approval=False, rule_id=<grant_id>`.

### 4.3 `control_plane.py` shim

The existing `authorize()` function is rewritten as a one-liner delegation:
```python
def authorize(actor: str, tool: str, data_classification: str, policies=None) -> Decision:
    pd = pdp.evaluate(actor, tool, data_classification)
    return Decision(
        allowed=pd.allowed,
        reason=pd.reason,
        requires_approval=pd.requires_approval,
        rule_id=pd.rule_id,
        policy_bundle_hash=pd.policy_bundle_hash,
    )
```
`Decision` gains two new fields (`rule_id`, `policy_bundle_hash`) with defaults of `""` so
existing call sites that pattern-match on `Decision.allowed` continue to work unchanged.

### 4.4 Audit event extension

`authorize.decided` events gain:
```json
{
  "rule_id": "tool-permissions@0.1.0/grant-pedro-internal",
  "policy_bundle_hash": "a1b2c3d4e5f60001"
}
```
These fields are optional in backward-compatibility mode (empty string when
running against a pre-0005 policy bundle). New tests (`test_policy_audit.py`)
require them.

### 4.5 Classification cross-check

At workflow run start, before any step execution:
```python
def _cross_check_classification(plan: ValidatedWorkflowPlan, pdp_bundle: PolicyBundle) -> None:
    for step in plan.steps:
        tool_manifest = ToolRegistry().load_manifest(step.artifact_id)
        declared = tool_manifest.get("data_classification")
        if declared and declared != plan.data_classification:
            raise ClassificationMismatch(
                f"Tool '{step.artifact_id}' declares '{declared}' but run "
                f"classification is '{plan.data_classification}'"
            )
```
Emits `runtime.refused(reason=classification_mismatch)` before any `workflow.opened`.

### 4.6 Exclusions

- No condition predicates in v1 (`conditions: []` is schema-valid but ignored by the PDP).
- No policy templating, inheritance, or parametric rules.
- No model-routing policy evaluation through PDP in v1 (model routing stays a separate
  `model-routing.yml` read by `observability.py`; wired in a future spec).

---

## 5. Schema extensions and migration

### 5.1 `policy.schema.json` (new)

Defines the canonical schema for `tool-permissions.yml`, `bundle.yml`. Every
`policies/*.yml` except `data-classification.yml` must validate against this.

### 5.2 `tool-permissions.yml` migration

Add `version`, `id` to every rule. No semantic changes to v1. Hash-pins in
`bundle.yml` computed after migration. `make validate` runs the new schema check.

### 5.3 `runtime.schema.json` addition

```yaml
policy:
  type: object
  properties:
    bundle_path:
      type: string
      default: "policies/bundle.yml"
```

### 5.4 New validation rules

| Rule | Failure |
|---|---|
| `check_policy_bundle_valid` | `policies/bundle.yml` missing or not schema-valid |
| `check_policy_file_hashes` | Any policy file's actual sha256 ≠ hash in bundle.yml |
| `check_policy_rules_have_ids` | Any grant or deny_always rule missing `id` field |
| `check_classification_cross_reference` | Tool manifest `data_classification` not in `data-classification.yml` enum |

---

## 6. Acceptance criteria

### 6.1 Functional

| # | Criterion |
|---|---|
| F1 | `pdp.evaluate("*", "static-analyzer", "internal")` returns `PolicyDecision(allowed=True, rule_id=<grant-id>, policy_bundle_hash=<hash>)`. |
| F2 | `pdp.evaluate("*", "unknown-tool", "internal")` returns `PolicyDecision(allowed=False, rule_id="__unknown_tool")`. |
| F3 | A policy change (bump version, update hash) causes `policy_bundle_hash` in the next run's audit events to change, detectable by comparing two run audit logs. |
| F4 | `make policy-test` runs all declarative YAML test cases in `policies/tests/` and fails on any mismatch. |
| F5 | `make policy-diff v1=0.1.0 v2=0.2.0` prints a structured diff of changed rules between two bundle versions. |
| F6 | Classification cross-check: a run whose plan references a tool declaring `data_classification: private` but submitted with `data_classification: internal` is refused before `workflow.opened` with `reason=classification_mismatch`. |

### 6.2 Audit invariants

| # | Criterion |
|---|---|
| A1 | Every `authorize.decided` event in a 0005+ run carries non-empty `rule_id` and `policy_bundle_hash`. |
| A2 | The `policy_bundle_hash` in `authorize.decided` matches `sha256(bundle.yml + referenced file hashes)` computed independently. |
| A3 | Two runs using different policy bundles produce different `policy_bundle_hash` values in their `authorize.decided` events. |

### 6.3 Backward compatibility

| # | Criterion |
|---|---|
| B1 | The full Spec 0002 acceptance suite passes unchanged (all `test_runtime_*.py`). |
| B2 | `control_plane.authorize()` call signature is unchanged. |
| B3 | Existing `Decision(allowed, reason, requires_approval)` destructuring in call sites continues to work; new fields default to `""`. |

### 6.4 Policy test coverage

| # | Criterion |
|---|---|
| P1 | `policies/tests/` contains at least: allow baseline, deny unknown tool, deny classification ceiling, deny hard-deny rule, requires_approval gate. |
| P2 | A policy file with a missing rule `id` fails `make validate` before `make test`. |

---

## 7. Implementation tracks

1. **Track A — Schema:** `policy.schema.json`, `bundle.yml` manifest, `tool-permissions.yml` migration (add `id` fields, version), `check_policy_*` validation rules in `validate.py`.
2. **Track B — PDP:** `pdp.py` module, `PolicyDecision` dataclass, `evaluate()`, bundle hash computation, classification cross-check.
3. **Track C — Shim:** Update `control_plane.py` to delegate to `pdp.evaluate()`. Extend `Decision` with `rule_id` / `policy_bundle_hash` (defaulted). No call-site changes.
4. **Track D — Audit extension:** Extend `authorize.decided` events with `rule_id` + `policy_bundle_hash`. Update `audit.py` schema if needed.
5. **Track E — Policy tests:** `policies/tests/` YAML cases, `make policy-test` target, `make policy-diff` target.
6. **Track F — Acceptance tests:** `test_policy_audit.py`, `test_pdp.py`, backward-compatibility suite.

---

## 8. Decisions (locked)

| # | Decision | Basis |
|---|---|---|
| D40 | PDL is a YAML dialect evaluated by a Python PDP, not Rego/OPA | YAGNI for a single-actor personal system; L4 requirement is auditability and versioning, not full Rego power; OPA is a future render target |
| D41 | `rule_id` format is `<file>@<version>/<rule_id>` to embed both policy file version and rule identity | Self-contained in audit log without cross-referencing the policy file |
| D42 | `policy_bundle_hash` is sha256 of the entire bundle manifest (including per-file hashes) | Matches Spec 0004 D34 `policy_bundle_hash` in the Hatchet RunnerDecision; reuses the existing hash-pin pattern |
| D43 | Classification cross-check is a preflight (before `workflow.opened`), not per-step | Fail fast before any side effect; the cross-check is a static analysis of the plan, not a runtime authorization |
| D44 | `control_plane.py` is a shim, not deleted | Backward compatibility; all test files and runtime.py import it; changing the import chain is a separate refactor |
| D45 | No condition predicates in v1 | YAGNI; current grants are unconditional; add conditions when the first time-of-day or environment-based gate is needed |

---

## 9. Sequencing

Spec 0005 is in the **L3–L4 AQS band (1.0–1.5)**:

- **High Impact** — closes the Art. IV structured-audit gap for authorization; enables policy PR reviews without reading Python; pins policy bundle hash in Hatchet RunnerDecision (closing a Spec 0004 open item).
- **Medium Risk Reduction** — policy versioning prevents silent policy drift across suspend/resume (Spec 0003 D24 formally realized).
- **High Confidence** — the PDP is a pure evaluator over YAML data; no new runtime dependencies; no concurrency.
- **Low–Medium Effort** — six tracks; two new modules (`pdp.py`, `policy.schema.json`); one migration (`tool-permissions.yml`); ~20 tests; two new `make` targets.
- **Low Complexity** — the existing control_plane logic is 77 lines; the PDL schema is a straightforward formalization of it.
- **Low Dependency Risk** — no new Python dependencies; `jsonschema` already present; `yaml` already present.

Spec 0006 (first mutating tool + compensation hook, per Spec 0003 D26) is the natural sequel — a mutating tool requires a governed policy grant with approval gate, which Spec 0005's PDL supports cleanly.

---

## 10. References

- `.os/constitution.md` v1, Articles I–IV.
- `.os/maturity/ladder.md` — L4 policy-as-code engine gate.
- `.os/bin/control_plane.py` — existing 77-line Python PDP being replaced.
- `.os/policies/tool-permissions.yml`, `data-classification.yml`, `model-routing.yml` — migrated.
- Spec 0003 §4.3 (Art. III / D24 — re-check on resume; pinned policy bundle per segment).
- Spec 0004 §4.1 (`policy_bundle_hash` in `RunnerDecision`; worker fails closed on mismatch).
- Spec 0004 §4.4 (tier selection uses policy bundle; D38 — authorize in worker-trusted code).
- OPA / Rego docs — future render target reference only; not imported in v1.
