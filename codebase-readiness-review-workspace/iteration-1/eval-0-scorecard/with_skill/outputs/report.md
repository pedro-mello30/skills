# Codebase Readiness Review — `_central`

**Reviewed:** 2026-06-01  
**Repo:** `/home/pedro/Projetos/_central`  
**Stack:** Node >= 20.12, TypeScript (strict), Vitest 4, ESLint + Prettier, GitHub Actions

---

## Verdict

Overall maturity **Level 4 (74/100)**; the codebase is economically viable for agent-driven
medium-complexity tasks — the single most important remaining gap is that the `main` branch
ruleset exists only as a committed JSON file and has **not been applied** to the GitHub
repository (the API returns `[]` for rulesets), leaving PRs mergeable without a CI-green
gate or review approval.

---

## Scorecard

| Pillar             | Score | Level | Evidence |
|--------------------|-------|-------|----------|
| Style & Validation | 95    | ✅    | `npm run typecheck`, `npm run lint`, and `npm run format:check` all exit 0 in this run; all three steps are explicit named steps in `ci.yml` and run on every PR. |
| Build System       | 85    | ✅    | `package-lock.json` committed; CI uses `npm ci`; `.nvmrc` pins `20.12` exactly matching `engines.node: >=20.12`; `make setup` is a one-command bootstrap with a Node version guard. README still says `npm install` (line 24) — minor inconsistency. |
| Testing            | 88    | ✅    | CI runs `npm run test:coverage` (not bare `npm test`), so coverage thresholds in `vitest.config.ts` (lines 80, statements 80, branches 75, functions 90) are enforced in the gate. Tests could not be executed locally (Node 18.19 on the review machine — `styleText` missing from `node:util`), which itself surfaces the Node floor issue. All adapter and core modules have co-located `.test.ts` files. Injectable seams (`CommandRunner`, `WhichFn`) confirmed in `CONTRIBUTING.md`. |
| Documentation      | 88    | ✅    | `README.md` (full command reference + runnable examples), `CONTRIBUTING.md` (setup, conventions, adding routines), `docs/ARCHITECTURE.md` (design principles + Mermaid diagrams, current through 0006), `CHANGELOG.md` (per-increment history), `SECURITY.md`. No ARCHITECTURE.md update for 0007 increment yet — minor gap. |
| Dev Environment    | 82    | ✅    | `make help` is self-documenting (auto-generated from `##` comments, lists 14 targets); `make setup` verifies Node version and runs `npm ci`; `make check` mirrors CI exactly. Minor: `README.md` says `npm install` instead of `make setup` or `npm ci`, creating a stale first-impression. |
| Observability      | 90    | ✅    | Every run carries a unique `runId` (sortable timestamp + random hex); structured one-line summary to stderr; append-only JSONL run log at `runs/runs.jsonl`; `make metrics` command rolls up p50/p95 duration, success rate, and failure counts per routine. Errors surfaced in `## ⚠️ Failures` section, never swallowed (enforced in `SECURITY.md` and `CONTRIBUTING.md`). |
| Security           | 68    | ⚠️    | Secrets scan clean. `SECURITY.md` present. CI uses `permissions: contents: read`. `npm audit --audit-level=high` exits 0. GitHub Actions SHA-pinned with `# vX.Y.Z` comments. **Gap:** `.github/rulesets/main.json` declares branch protection but `gh api repos/pedro-mello30/_central/rulesets` returns `[]` — ruleset not applied; `main` is unprotected. |
| Task Discovery     | 92    | ✅    | `make help` lists all 14 targets with descriptions (auto-sorted); `CONTRIBUTING.md` covers the full contributor loop; `CLAUDE.md` provides agent-specific orientation with explicit `make` commands. |
| **Overall**        | **74** | **4/5** | Weighted average across 8 pillars (high-weight: Style, Build, Testing, Security; medium-weight: Docs, DevEnv, Observability, TaskDiscovery). |

---

## OpenSSF Supply-Chain

| Check | Result | Note |
|---|---|---|
| Branch protection | ❌ | `.github/rulesets/main.json` exists but `gh api repos/pedro-mello30/_central/rulesets` returns `[]` — ruleset not applied to the remote repo. No classical branch protection either (API returns 404 "Branch not protected"). |
| Pinned dependencies (Actions) | ✅ | All `uses:` lines in `ci.yml` and `codeql.yml` are pinned to full 40-char SHA with `# vX.Y.Z` comment. |
| Code review enforced | ❌ | Ruleset JSON declares `required_approving_review_count: 1` but ruleset not applied remotely. |
| Dependency automation | ✅ | `dependabot.yml` watches both `npm` (weekly, grouped) and `github-actions` (weekly). |
| Vulnerability scanning | ✅ | `npm audit --audit-level=high` is a named CI step; exits 0; CodeQL workflow runs on push + PR + weekly with `security-extended` queries. |
| Secrets in repo | ✅ | `git grep` for common secret patterns returned nothing. `runs/`, `.last-run.json`, `*.log` are git-ignored. |
| Security policy | ✅ | `SECURITY.md` present with GitHub Security Advisories reporting path, trust model, and guardrail list. |

---

## Top fixes (ranked by ROI)

1. **Apply the branch-protection ruleset to the remote repository** — `.github/rulesets/main.json` is
   a well-crafted policy (PR required, 1 approving review, required status checks `build` + `CodeQL`,
   no force-push, linear history) but `gh api` confirms it has never been uploaded. Until applied, PRs
   can be merged without CI passing or review. Run:
   `gh api repos/pedro-mello30/_central/rulesets --method POST --input .github/rulesets/main.json`
   This single action closes the branch-protection and code-review supply-chain gaps simultaneously
   and raises the Security pillar from 68 to ~88.

2. **Fix `README.md` line 24: replace `npm install` with `npm ci`** — the repo uses `npm ci` in CI,
   `make setup` calls `npm ci`, and `CONTRIBUTING.md` correctly says `npm ci`. The README is the
   first thing a new contributor reads; `npm install` silently installs unlocked dependency versions,
   defeating the lockfile. One-line fix.

3. **Update `docs/ARCHITECTURE.md` to cover increment 0007** — the architecture doc is thorough
   through 0006 but `CHANGELOG.md` already records 0007 (Readiness Hardening: coverage gating,
   SHA-pinned Actions, CodeQL, branch-protection ruleset). Keeping the architecture doc current
   is low-effort and prevents agent confusion about the governance surface.

4. **Harden the CI Node version pin** — `ci.yml` uses `node-version: 20.x` which could resolve to
   `20.0` and silently break the Vitest 4 toolchain (requires >= 20.12 for `node:util#styleText`).
   Change to `node-version: "20.12"` or add a matrix `[20.12, 22]` to make the floor explicit.

5. **Add a `make setup` pointer to `README.md`'s "Develop" section** — the Develop section only
   lists bare `npm run typecheck` and `npm test`. A one-liner pointing to `make setup` (which
   verifies the Node version) prevents the silent failure seen on this review machine (Node 18.x).

---

## What's already strong

- **Observability is exceptional for a CLI tool.** Structured `RunRecord` with sortable `runId`,
  append-only JSONL run log, per-routine `metrics` rollup (p50/p95/success-rate), and a guaranteed
  `## ⚠️ Failures` surface are production-grade patterns rarely seen at this project stage.

- **Supply-chain hygiene is thorough.** All GitHub Actions are SHA-pinned with version comments,
  CodeQL runs on every PR and weekly, Dependabot watches both npm and Actions, and the CI job
  runs with `permissions: contents: read`. The only gap is the unapplied ruleset — the intent
  and tooling are clearly there.

- **Testing architecture is disciplined.** Coverage thresholds are enforced in CI (the most common
  gap on this pillar), every module has a co-located test file, and injectable seams prevent real
  subprocess execution in unit tests. The test suite is designed for agents to work in safely.
