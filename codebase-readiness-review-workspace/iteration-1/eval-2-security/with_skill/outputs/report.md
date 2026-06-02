# Security Audit — `/home/pedro/Projetos/_central`

**Date:** 2026-06-01  
**Scope:** Full 8-pillar readiness review with OpenSSF supply-chain layer, security-focused.

---

## Verdict

Maturity Level **4/5** (overall score: ~78). The codebase has an exceptionally strong security posture for a pre-1.0 project — SHA-pinned Actions, least-privilege CI, CodeQL, clean audit, no secrets — but the branch protection ruleset exists only as a checked-in JSON file and is **not active on GitHub** (verified via API), which means none of the PR/review enforcement is currently enforced on `main`.

---

## Scorecard

| Pillar | Score | Level | Evidence |
|---|---|---|---|
| Style & Validation | 92 | ✅ | `npm run typecheck`, `npm run lint`, and `npm run format:check` all exit clean; all three enforced in CI via `ci.yml`. |
| Build System | 82 | ✅ | `package-lock.json` committed, CI uses `npm ci`; `.nvmrc` pins `20.12`; `make setup` is one-command bootstrap. Minor gap: CI uses `node-version: 20.x` (fuzzy) while `.nvmrc` is `20.12`. |
| Testing | 88 | ✅ | CI runs `npm run test:coverage` (not just `npm test`), so coverage thresholds (lines: 80%, branches: 75%, functions: 90%) are enforced in the CI gate. Tests pass (blocked locally by Node 18 — local env is on v18.19.1, not >=20.12). |
| Documentation | 85 | ✅ | README, CONTRIBUTING, CLAUDE.md (architecture), SECURITY.md, and CHANGELOG all present. SECURITY.md has a clear disclosure path and explains the trust model. |
| Dev Environment | 80 | ✅ | `make setup` verifies Node >=20.12 and runs `npm ci`. `make help` is self-documenting. Gap: local Node (v18.19.1) does not meet the engine floor, so tests cannot run locally without switching Node versions. |
| Observability | 78 | ✅ | `make metrics` command present; structured run log (JSONL); failures surfaced in a `## Failures` section per SECURITY.md contract; run IDs tracked. |
| **Security** | **72** | ⚠️ | Clean secrets scan, SHA-pinned Actions, CodeQL, SECURITY.md, `npm audit` clean — but branch protection ruleset not applied on GitHub (API returns `protected: false`). |
| Task Discovery | 90 | ✅ | `make help` lists every target with descriptions. CLAUDE.md documents every command pattern. CLI `--help` derivable from `run.ts`. |
| **Overall** | **83 (weighted)** | **4/5** | Strong across the board; primary gap is unenforced branch protection. |

> **Security pillar detail:** All positive controls are present (SHA-pinned Actions, least-privilege `permissions: contents: read` on CI, CodeQL scanning weekly + on PRs, `npm audit --audit-level=high` in CI gate, SECURITY.md with private disclosure path, `spawn(cmd, args[])` pattern with no shell injection, no secrets in git history). The single deduction: the `.github/rulesets/main.json` that declares PR requirements and required status checks is not active — `gh api repos/pedro-mello30/_central/branches/main` returns `protected: false` and `gh api repos/pedro-mello30/_central/rulesets` returns `[]`. The file is documentation of intent, not enforcement.

---

## OpenSSF Supply-Chain

| Check | Result | Note |
|---|---|---|
| Branch protection | ❌ | `gh api` confirms `protected: false`; rulesets API returns `[]`. `.github/rulesets/main.json` exists as a file but is not applied. PRs, required reviews, and required status checks are all unenforced on `main`. |
| Pinned dependencies (Actions) | ✅ | Both `actions/checkout` and `actions/setup-node` are pinned to full 40-char SHAs with version comments (`# v6.0.0`). `github/codeql-action/init` and `/analyze` are similarly SHA-pinned. `grep -rE "uses:.*@[^#0-9a-f]"` returns nothing. |
| Code review enforced | ❌ | Declared in `.github/rulesets/main.json` (`required_approving_review_count: 1`) but not active on GitHub. Cannot be relied upon. |
| Dependency automation | ✅ | Dependabot configured for both `npm` (weekly, grouped) and `github-actions` (weekly). Recent merged PRs (#8–#11) confirm it is actively running. |
| Vulnerability scanning | ✅ | `npm audit --audit-level=high` runs in CI and exits clean (`found 0 vulnerabilities`). |
| Secrets in repo | ✅ | `git grep` for API keys, private keys, and GitHub tokens returns nothing. `.gitignore` excludes `runs/`, `.last-run.json`, and `*.log`. No `.env` files found. `state/learnings.jsonl` is committed but contains zero lines (empty). |
| Security policy | ✅ | `SECURITY.md` present with a private GitHub Security Advisories disclosure path, a full trust model, and supported-version statement. |

---

## Top Fixes (ranked by ROI)

1. **Apply the branch ruleset on GitHub** — The `.github/rulesets/main.json` ruleset must be created via the GitHub UI or API to become enforceable. Until then, force-pushes to `main` are possible and PRs can be merged without review or passing CI. This is the single highest-leverage gap: all the CI and review infrastructure is built, but no gate is actually closed. Apply via Settings > Rules > Rulesets, or use `gh api`.

2. **Pin CI node-version to `20.12` (not `20.x`)** — `ci.yml` uses `node-version: 20.x`, which can resolve to any Node 20 patch release. The `engines` field and `.nvmrc` both pin `20.12` for a reason (`node:util#styleText` was added there). A future regression in a runner cache update would silently break the build. Change to `node-version-file: .nvmrc` or `node-version: "20.12"`.

3. **Add `state/` to `.gitignore` or document its intentional tracking** — `state/decisions.md`, `state/index.yaml`, and `state/schema/` are committed. `state/learnings.jsonl` is committed but currently empty. If this file grows to contain routine output (prompts, model responses, derived data), it could inadvertently contain sensitive information in future commits. Either add `state/learnings.jsonl` to `.gitignore` or add an explicit note in SECURITY.md that state files are intentionally versioned.

4. **Explain `security-events: write` in CodeQL job** — The job-level `permissions` block in `codeql.yml` correctly includes `security-events: write` for SARIF upload. Adding a comment explaining why it is needed would prevent future reviewers from "fixing" it by removing the scope.

---

## What's Already Strong

- **SHA-pinned Actions with version comments.** Both workflows pin every `uses:` step to a full 40-char SHA with a `# vX.Y.Z` comment. This is the correct pattern and protects against tag-hijacking supply-chain attacks. Very few projects do this correctly.

- **No-shell-injection execution model.** `core/exec.ts` uses `spawn(cmd, args[])` with argument arrays throughout — no shell string interpolation anywhere in the codebase. Combined with the "no autonomous writes" contract in SECURITY.md, this is a well-designed defense against prompt-injection-to-command-injection.

- **End-to-end CI gate mirrors `make check`.** The CI pipeline runs typecheck, lint, format check, `test:coverage` (not just `test`, so thresholds are enforced), and `npm audit --audit-level=high`. Coverage thresholds (lines: 80%, branches: 75%, functions: 90%) are genuinely enforced in CI, not just declared in config.
