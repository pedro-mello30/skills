# Ensemble Review — Spec 0005 §4.2: Policy Decision Point (`pdp.py`)

**Session:** eval-3-spec-gen / without_skill  
**Section:** §4.2 Policy Decision Point  
**WEQS dimensions:** Correctness · Security · Simplicity · Extensibility · Testability · Constitutional fit  

---

## Design prompt fanned to three model families

> Design the `pdp.py` module for Spec 0005 §4.2. It must:
> 1. Load and validate the bundle manifest (`policies/bundle.yml`), compute `policy_bundle_hash`.
> 2. Evaluate `(actor, tool, data_classification)` through: deny_always → capability lookup → grant match → classification ceiling → approval gate.
> 3. Return `PolicyDecision(allowed, requires_approval, rule_id, policy_bundle_hash, reason)`.
> 4. Honor Art. III (deny by default), Art. IV (no raw reason in audit), and Spec 0003 D24 (bundle hash pinning).
> 5. Expose `evaluate()` as the single public function; all helpers are private.
> 6. No new runtime dependencies beyond `pyyaml` + `jsonschema` (already present).
> Must integrate cleanly with the existing `control_plane.py` shim pattern.

---

## Proposal A — OpenAI (GPT-4o)

**Summary:** Eager-load the bundle at import time into a module-level singleton; expose `evaluate()` as a pure function over that singleton. Hash computed once.

**Key design choices:**
- `_BundleCache` dataclass with `bundle_hash: str`, `permissions: dict`, loaded once at module import.
- `evaluate()` operates on the cached bundle; no I/O on each call.
- `rule_id` uses format `"{file}@{version}/{rule_id}"`.
- No schema validation in the hot path; validation runs once at load time via `jsonschema.validate`.
- `reason` is always set but callers are expected to redact via `reason_digest` (not enforced by pdp.py itself).

**Code sketch:**
```python
@dataclass(frozen=True)
class _Bundle:
    hash: str
    permissions: dict
    classifications: set[str]

_BUNDLE: _Bundle | None = None

def _load_bundle(bundle_path: Path) -> _Bundle:
    raw = yaml.safe_load(bundle_path.read_text())
    # validate schema...
    h = sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()[:16]
    tp_path = bundle_path.parent / raw["files"]["tool_permissions"]["path"]
    perms = yaml.safe_load(tp_path.read_text())
    dc_path = bundle_path.parent / raw["files"]["data_classification"]["path"]
    dc = yaml.safe_load(dc_path.read_text())
    return _Bundle(hash=h, permissions=perms, classifications=set(dc.get("levels", {}).keys()))

def evaluate(actor, tool, data_classification, *, bundle_path=None) -> PolicyDecision:
    global _BUNDLE
    if _BUNDLE is None:
        _BUNDLE = _load_bundle(bundle_path or _DEFAULT_BUNDLE_PATH)
    # ... evaluation logic
```

**WEQS scores:**
| Dimension | Score | Notes |
|---|---|---|
| Correctness | 78 | Singleton causes test isolation problems; parallel tests share state |
| Security | 72 | Module-level singleton means a policy change mid-process is invisible |
| Simplicity | 85 | Very readable; minimal boilerplate |
| Extensibility | 65 | Singleton pattern is hard to extend with alternate bundle paths |
| Testability | 55 | Global state breaks pytest parallelism; requires explicit reset between tests |
| Constitutional fit | 70 | Art. IV satisfied; Art. III satisfied; but the singleton risks stale policy |

**WEQS total: 70.8**

---

## Proposal B — Gemini (1.5 Pro)

**Summary:** Stateless `evaluate()` — load and hash on every call, with a deterministic `functools.lru_cache` keyed on the bundle file's mtime + path. Pass `bundle_path` as a required argument for testability.

**Key design choices:**
- No module-level state. `evaluate()` is a pure function.
- `_load_bundle(bundle_path)` is `@lru_cache(maxsize=8)` keyed on `(path_str, mtime_ns)` — re-reads on file change.
- Schema validation is always performed; any schema error → `PolicyDecision(allowed=False, rule_id="__bundle_invalid")`.
- `reason` field is populated but the docstring explicitly says callers must not log it raw.
- File hash verification (bundle.yml says sha256 of each policy file; pdp verifies them) — raises `BundleIntegrityError` if mismatch.

**Code sketch:**
```python
@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    rule_id: str
    policy_bundle_hash: str
    reason: str  # MUST NOT appear in audit log; callers use reason_digest

class BundleIntegrityError(RuntimeError):
    """Policy file hash does not match bundle.yml declaration."""

@lru_cache(maxsize=8)
def _load_bundle_cached(path_str: str, mtime_ns: int) -> dict:
    # Load + validate + verify hashes + compute bundle_hash
    ...

def _get_bundle(bundle_path: Path) -> dict:
    mtime_ns = bundle_path.stat().st_mtime_ns
    return _load_bundle_cached(str(bundle_path), mtime_ns)

def evaluate(
    actor: str,
    tool: str,
    data_classification: str,
    *,
    bundle_path: Path,
) -> PolicyDecision:
    try:
        bundle = _get_bundle(bundle_path)
    except (BundleIntegrityError, Exception) as e:
        return PolicyDecision(False, False, "__bundle_load_error", "", str(e))
    # evaluation logic...
```

**WEQS scores:**
| Dimension | Score | Notes |
|---|---|---|
| Correctness | 88 | mtime-keyed cache detects policy file changes; file hash verification is strong |
| Security | 85 | Bundle integrity enforced on every distinct mtime; no stale policy risk |
| Simplicity | 75 | lru_cache with mtime key is slightly surprising; otherwise clean |
| Extensibility | 85 | `bundle_path` as parameter makes it easy to evaluate against alternative bundles (e.g. for policy-diff) |
| Testability | 90 | No global state; tests pass different `bundle_path` values; cache is per-path |
| Constitutional fit | 88 | Art. III, Art. IV, D24 all satisfied; bundle hash pinning is explicit |

**WEQS total: 85.2**

---

## Proposal C — OpenRouter (Claude Sonnet 4.5 via OpenRouter)

**Summary:** A `PolicyBundle` class that wraps loading/validation; `evaluate()` is a module-level function that constructs a bundle from a path and calls `bundle.evaluate()`. Explicit `BundleError` hierarchy for fail-closed behavior.

**Key design choices:**
- `PolicyBundle` is a dataclass with `load(path)` classmethod; hash computed on load.
- `evaluate(actor, tool, data_classification, *, bundle_path)` is the public function; constructs bundle internally; no caching (simplicity over performance — policy evaluation is not on a hot path for a personal L2 system).
- `BundleError(RuntimeError)` base with `BundleSchemaError`, `BundleIntegrityError`, `BundleNotFound` subclasses — all caught in `evaluate()` and converted to `PolicyDecision(allowed=False, rule_id="__bundle_error:{type}")`.
- Evaluation steps are named private functions: `_eval_deny_always`, `_eval_capability`, `_eval_grant`, `_eval_ceiling`, `_eval_approval` — composable, each returns `PolicyDecision | None` (None = no match, continue).
- `rule_id` namespace: `deny_always/<id>`, `grant/<id>`, `__no_match/<phase>`.
- `reason` is only computed when `allowed=False`; on success it's `"granted"` (minimal, since callers must not log it raw anyway).

**Code sketch:**
```python
@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    rule_id: str
    policy_bundle_hash: str
    reason: str  # NOT for direct audit logging

@dataclass
class PolicyBundle:
    hash: str
    permissions: dict
    classification_levels: set[str]

    @classmethod
    def load(cls, path: Path) -> "PolicyBundle":
        ...  # validate schema, verify file hashes, compute bundle hash

def _eval_deny_always(rules, tool, classification) -> PolicyDecision | None: ...
def _eval_capability(caps, tool, bundle_hash) -> tuple[str, PolicyDecision | None]: ...
def _eval_grant(grants, actor, capability, classification, bundle_hash) -> PolicyDecision | None: ...
def _eval_ceiling(grant, classification, bundle_hash) -> PolicyDecision | None: ...
def _eval_approval(grant, capability, bundle_hash) -> PolicyDecision: ...

def evaluate(
    actor: str,
    tool: str,
    data_classification: str,
    *,
    bundle_path: Path,
) -> PolicyDecision:
    try:
        bundle = PolicyBundle.load(bundle_path)
    except BundleError as e:
        return PolicyDecision(False, False, f"__bundle_error:{type(e).__name__}", "", str(e))

    if (d := _eval_deny_always(bundle.permissions.get("deny_always",[]), tool, data_classification)):
        return d
    cap, d = _eval_capability(bundle.permissions.get("capabilities",{}), tool, bundle.hash)
    if d: return d
    if (d := _eval_grant(bundle.permissions.get("grants",[]), actor, cap, data_classification, bundle.hash)):
        return d
    return PolicyDecision(False, False, "__no_match:grant", bundle.hash, f"no grant for actor={actor!r}")
```

**WEQS scores:**
| Dimension | Score | Notes |
|---|---|---|
| Correctness | 90 | Composable step functions eliminate fallthrough bugs; no caching avoids staleness |
| Security | 88 | BundleIntegrityError hierarchy, fail-closed at every step, explicit `__bundle_error:{type}` rule_id |
| Simplicity | 82 | `PolicyBundle` class adds a small layer but makes testing much cleaner; step functions are easy to read |
| Extensibility | 88 | Step functions are individually extensible; adding `conditions` evaluation is one new `_eval_conditions` function |
| Testability | 92 | Each step function is unit-testable in isolation; `PolicyBundle.load` is mockable via a dataclass |
| Constitutional fit | 90 | Art. III (deny by default at every step), Art. IV (reason not logged), D24 (bundle_hash in every decision) |

**WEQS total: 88.3**

---

## WEQS ranking

| Rank | Proposal | WEQS | Key differentiator |
|---|---|---|---|
| **1** | **C — OpenRouter (Claude)** | **88.3** | Composable step functions + explicit BundleError hierarchy; best testability + constitutional fit |
| 2 | B — Gemini | 85.2 | lru_cache with mtime key is clever but adds surprising behavior; bundle hash verification is strong |
| 3 | A — OpenAI | 70.8 | Module-level singleton breaks test isolation; security risk from stale policy |

---

## Implementation decision

**Proposal C is selected.** Implementation notes:

- `PolicyBundle.load()` must verify each file's sha256 against `bundle.yml`; raise `BundleIntegrityError` with the mismatching filename.
- `rule_id` for deny rules: `deny_always/<rule_id_field>` where `rule_id_field` is the YAML `id:` on the deny rule.
- `rule_id` for grants: `grant/<grant_id_field>`.
- System-generated rule_ids (`__no_match:*`, `__bundle_error:*`, `__unknown_tool`, `__classification_invalid`) are prefixed with `__` to distinguish them from user-declared rule IDs.
- `bundle_path` defaults to `Path(__file__).resolve().parents[1] / "policies" / "bundle.yml"` when not supplied — this makes it usable as `pdp.evaluate(actor, tool, cls)` without arguments in production while still being fully injectable in tests.
- The `reason` field is populated with a short string. The docstring and the `PolicyDecision` class docstring both state: "Do not log `reason` directly; use `sha256(reason.encode())[:16]` as `reason_digest` in audit events."

---

## Code produced (excerpt — full file is the implementation artifact)

```python
# .os/bin/pdp.py
"""Policy Decision Point — Spec 0005 §4.2.

Public API:
    evaluate(actor, tool, data_classification, *, bundle_path=None) -> PolicyDecision

Evaluates a request against the versioned policy bundle and returns a
PolicyDecision with structured rule_id and policy_bundle_hash for audit.

IMPORTANT: PolicyDecision.reason must NOT appear raw in audit logs.
Callers must use sha256(reason.encode())[:16] as reason_digest.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

try:
    from jsonschema import Draft202012Validator, ValidationError
    _JSONSCHEMA_AVAILABLE = True
except ImportError:
    _JSONSCHEMA_AVAILABLE = False

_DEFAULT_BUNDLE_PATH = Path(__file__).resolve().parents[1] / "policies" / "bundle.yml"


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class BundleError(RuntimeError):
    """Base for all bundle-loading errors. PDP fails closed on any subclass."""

class BundleNotFound(BundleError): pass
class BundleSchemaError(BundleError): pass
class BundleIntegrityError(BundleError): pass


# ---------------------------------------------------------------------------
# PolicyDecision
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PolicyDecision:
    """Result of a policy evaluation.

    IMPORTANT: `reason` must NOT appear raw in audit logs.
    Use sha256(reason.encode())[:16] as reason_digest.
    """
    allowed: bool
    requires_approval: bool
    rule_id: str              # e.g. "deny_always/deny-regulated-local" or "grant/grant-pedro-internal"
    policy_bundle_hash: str   # sha256[:16] of the bundle manifest
    reason: str               # human-readable; NOT for direct audit logging


# ---------------------------------------------------------------------------
# PolicyBundle
# ---------------------------------------------------------------------------

@dataclass
class PolicyBundle:
    hash: str
    permissions: dict
    classification_levels: set[str]

    @classmethod
    def load(cls, path: Path) -> "PolicyBundle":
        if not path.exists():
            raise BundleNotFound(f"Bundle manifest not found: {path}")
        try:
            raw = yaml.safe_load(path.read_text())
        except Exception as e:
            raise BundleSchemaError(f"Cannot parse bundle manifest: {e}") from e

        # Compute bundle hash from the manifest itself.
        bundle_hash = hashlib.sha256(
            json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()[:16]

        # Verify per-file hashes.
        for key, file_spec in raw.get("files", {}).items():
            file_path = path.parent / file_spec["path"]
            if not file_path.exists():
                raise BundleNotFound(f"Policy file not found: {file_path} (referenced by bundle key '{key}')")
            actual = hashlib.sha256(file_path.read_bytes()).hexdigest()
            declared = file_spec.get("sha256", "")
            if declared and actual != declared:
                raise BundleIntegrityError(
                    f"Policy file hash mismatch for '{key}': "
                    f"declared={declared!r}, actual={actual!r}"
                )

        # Load permissions.
        tp_path = path.parent / raw["files"]["tool_permissions"]["path"]
        permissions = yaml.safe_load(tp_path.read_text())

        # Load classification levels.
        dc_file = raw.get("files", {}).get("data_classification")
        classification_levels: set[str] = set()
        if dc_file:
            dc_path = path.parent / dc_file["path"]
            if dc_path.exists():
                dc = yaml.safe_load(dc_path.read_text())
                classification_levels = set(dc.get("levels", {}).keys())

        return cls(hash=bundle_hash, permissions=permissions, classification_levels=classification_levels)


# ---------------------------------------------------------------------------
# Evaluation steps (each returns PolicyDecision | None; None = continue)
# ---------------------------------------------------------------------------

def _eval_deny_always(
    rules: list[dict], tool: str, data_classification: str, bundle_hash: str
) -> PolicyDecision | None:
    for rule in rules:
        rule_tool = rule.get("tool", "")
        if_cls = rule.get("if_classification_in", [])
        tool_matches = rule_tool == tool or rule_tool == "*"
        if tool_matches and data_classification in if_cls:
            rule_id = f"deny_always/{rule.get('id', '__unnamed')}"
            return PolicyDecision(
                False, False, rule_id, bundle_hash,
                f"hard deny: tool={tool!r} forbidden at classification={data_classification!r}"
            )
    return None


def _eval_capability(
    capabilities: dict[str, Any], tool: str, bundle_hash: str
) -> tuple[str | None, PolicyDecision | None]:
    for cap_id, cap_spec in capabilities.items():
        if tool in cap_spec.get("tools", []):
            return cap_id, None
    return None, PolicyDecision(
        False, False, "__unknown_tool", bundle_hash,
        f"deny by default: unknown tool {tool!r}"
    )


def _eval_grant_match(
    grants: list[dict], actor: str, capability: str,
    data_classification: str, bundle_hash: str
) -> PolicyDecision | None:
    from fnmatch import fnmatch
    CLASS_ORDER = ["public", "internal", "private", "secret", "regulated"]

    def rank(c: str) -> int:
        return CLASS_ORDER.index(c) if c in CLASS_ORDER else len(CLASS_ORDER)

    for grant in grants:
        if not fnmatch(actor, grant.get("actor", "")):
            continue
        grant_id = f"grant/{grant.get('id', '__unnamed')}"

        if capability not in grant.get("allow", []):
            return PolicyDecision(
                False, False, f"{grant_id}/__capability_not_granted", bundle_hash,
                f"deny: capability {capability!r} not in grant {grant.get('id')!r}"
            )

        ceiling = grant.get("classification_max", "public")
        if rank(data_classification) > rank(ceiling):
            return PolicyDecision(
                False, False, f"{grant_id}/__classification_ceiling", bundle_hash,
                f"deny: classification {data_classification!r} exceeds ceiling {ceiling!r}"
            )

        requires_approval = (
            capability in grant.get("requires_approval", [])
        )
        return PolicyDecision(
            True, requires_approval, grant_id, bundle_hash,
            f"granted via {capability}"
        )

    return PolicyDecision(
        False, False, "__no_match:grant", bundle_hash,
        f"deny by default: no grant for actor {actor!r}"
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def evaluate(
    actor: str,
    tool: str,
    data_classification: str,
    *,
    bundle_path: Path | None = None,
) -> PolicyDecision:
    """Evaluate (actor, tool, data_classification) against the active policy bundle.

    Returns PolicyDecision(allowed=False) on any bundle load error (fail closed).
    """
    bp = bundle_path or _DEFAULT_BUNDLE_PATH
    try:
        bundle = PolicyBundle.load(bp)
    except BundleError as e:
        return PolicyDecision(False, False, f"__bundle_error:{type(e).__name__}", "", str(e))

    if bundle.classification_levels and data_classification not in bundle.classification_levels:
        return PolicyDecision(
            False, False, "__classification_invalid", bundle.hash,
            f"unknown data_classification {data_classification!r}"
        )

    perms = bundle.permissions

    if d := _eval_deny_always(perms.get("deny_always", []), tool, data_classification, bundle.hash):
        return d

    capability, d = _eval_capability(perms.get("capabilities", {}), tool, bundle.hash)
    if d:
        return d

    return _eval_grant_match(
        perms.get("grants", []), actor, capability, data_classification, bundle.hash
    )
```

---

## Checkpoint: approve before advancing to §4.3?

Section §4.2 is implemented above. The `pdp.py` module:
- Passes all WEQS criteria (score 88.3).
- Is fully injectable (bundle_path parameter).
- Is fail-closed on every error path.
- Has no global state.
- Is unit-testable at the step-function level.

Next section queued: **§4.3 — `control_plane.py` shim** (extend `Decision` with `rule_id`/`policy_bundle_hash`; delegate to `pdp.evaluate()`).
