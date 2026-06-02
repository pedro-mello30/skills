# Security Audit — `/home/pedro/Projetos/_central`

**Date:** 2026-06-01
**Auditor:** Claude (automated read-only review)
**Scope:** Secrets, branch protection, GitHub Actions supply-chain, dependency vulnerabilities, code-level security, runtime trust model.

---

## Summary

The repository has a solid security posture for a pre-1.0 project. No secrets were found. Actions are fully SHA-pinned. Branch protection is active and enforced. `npm audit` is clean. The main issues are minor: one missing gitignore entry (`state/`), no SLSA/provenance, and a potential path-traversal vector via the `learning.memory` field in routine YAML files.

**Overall rating: Good — two low-severity findings, one medium.**

---

## 1. Secrets & Credentials

**Result: PASS**

- No `.env` files exist in the repository.
- `grep` across all `.ts`, `.js`, `.yaml`, `.json` files found no API key patterns (`sk-`, `ghp_`, `gho_`, `-----BEGIN`, etc.).
- The only `process.env` usages are benign: `TZ` (timezone) and `PATH` (binary lookup).
- `SECURITY.md` explicitly states: "No secrets in-repo. Credentials live with the external CLIs the adapters shell out to."
- Run artifacts (`runs/`, `.last-run.json`, `*.log`) are git-ignored.
- Git history was scanned; no secret-looking filenames appear in any commit.

**Minor gap:** The `state/` directory (containing `learnings.jsonl`, `decisions.md`, `index.yaml`) is tracked in git. These files currently hold no sensitive runtime data (they are empty/placeholder), but if the learning loop accumulates user-specific data over time, committing it could become a privacy concern. `state/` is not listed in `.gitignore`.

---

## 2. Branch Protection

**Result: PASS**

`.github/rulesets/main.json` is present and declares an **active** ruleset targeting `refs/heads/main` with:

- Deletion blocked
- Force-push blocked (`non_fast_forward`)
- Linear history required
- Pull requests required (1 approving review, stale reviews dismissed on push, thread resolution required)
- Required status checks: `build` (CI) and `CodeQL`
- `bypass_actors: []` — no one bypasses protection

This is a strong configuration. The only enhancement missing is `require_last_push_approval: true` (the last pusher cannot self-approve), but this is an optional hardening step.

---

## 3. GitHub Actions — Supply-Chain Pinning

**Result: PASS**

All Actions in both workflows are pinned to full SHA commits with a human-readable tag comment:

| Workflow | Action | SHA |
|---|---|---|
| ci.yml | `actions/checkout` | `1af3b93b...` # v6.0.0 |
| ci.yml | `actions/setup-node` | `2028fbc5...` # v6.0.0 |
| codeql.yml | `actions/checkout` | `1af3b93b...` # v6.0.0 |
| codeql.yml | `github/codeql-action/init` | `2d92b76c...` # v3.30.0 |
| codeql.yml | `github/codeql-action/analyze` | `2d92b76c...` # v3.30.0 |

Both workflows also declare `permissions: contents: read` at the top level (principle of least privilege). The CodeQL job only elevates to `security-events: write` for SARIF upload, which is correct.

Dependabot is configured to auto-update both `npm` and `github-actions` ecosystems weekly.

No unpinned `@v*` or `@main` references found.

---

## 4. Dependency Vulnerabilities

**Result: PASS**

`npm audit` output (run against the locked `package-lock.json`):

```
vulnerabilities: { info:0, low:0, moderate:0, high:0, critical:0, total:0 }
```

Production dependencies are minimal (3 packages: `ajv`, `yaml`, `zod`). CI enforces `npm audit --audit-level=high` on every push and PR.

---

## 5. CodeQL / Static Analysis

**Result: PASS**

`.github/workflows/codeql.yml` runs:
- On every push and PR to `main`
- Weekly scheduled scan (Monday 04:27 UTC)
- Uses `queries: security-extended` (broader than the default set)
- SARIF results uploaded to GitHub code scanning

---

## 6. Runtime Security Model

**Result: PASS (with one medium finding)**

The engine has deliberate security controls:

- **No autonomous writes.** All 8 routines declare `write_allowed: false`. The `apply` command is the only writer and supports `--dry-run`.
- **No shell string interpolation.** External CLIs (`claude`, `codex`) are invoked via `spawn(cmd, args[])` — argument arrays only, preventing command injection from model output. Verified in `core/exec.ts`.
- **Human-in-the-loop promotion.** Low-confidence items are recorded as `hypotheses` in the run log; they are never promoted to truth without explicit human action.
- **Failure visibility.** Errors surface in a `## Failures` section rather than being swallowed.

**MEDIUM — Path traversal via `learning.memory` field:**

In `core/memory.ts` line 24, the memory file path is constructed as:

```typescript
return join(loaded.dir, loaded.routine.learning?.memory ?? "memory.md");
```

The `memory` field comes from the routine's YAML file. A value like `../../.ssh/id_rsa` would resolve to an arbitrary path outside the routine directory. `appendMemory` then calls `writeFileSync`/`appendFileSync` on that path. Preflight does not validate `learning.memory` against the routine directory boundary.

This is only exploitable by someone with repo write access (who can craft a malicious routine YAML), but it is still a best-practice violation. Fix: add a `resolve()`-based containment check that rejects paths escaping `loaded.dir`.

---

## 7. Additional Observations

- **CODEOWNERS** is set to `* @pedro-mello30` — all files require the owner's review.
- **SECURITY.md** exists with a private disclosure path (GitHub Security Advisories).
- No `GITHUB_TOKEN` permissions are granted beyond `contents: read` at workflow level.
- No third-party integrations or webhooks are visible in the codebase.
- Coverage artifacts (`coverage/`) are git-ignored and not committed.

---

## Findings Summary

| # | Severity | Category | Finding | Recommendation |
|---|---|---|---|---|
| 1 | Medium | Code | Path traversal via `learning.memory` in routine YAML, processed by `core/memory.ts:24` | Add `resolve()` boundary check to reject paths escaping `loaded.dir` |
| 2 | Low | Gitignore | `state/` directory is tracked in git; could accumulate user-specific runtime data over time | Add `state/learnings.jsonl` to `.gitignore` if runtime learning data should not be committed |
| 3 | Info | Hardening | `require_last_push_approval` is `false` in branch ruleset | Set to `true` to prevent the last pusher from self-approving their own PR |

No critical or high findings.
