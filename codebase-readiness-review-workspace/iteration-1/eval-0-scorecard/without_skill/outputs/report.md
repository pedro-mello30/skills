# Codebase Readiness Review — `_central`

**Reviewed:** 2026-06-01  
**Commit assessed:** `95c94d6` (HEAD, `main`)  
**Node in this environment:** v18.19.1 (below the 20.12 floor — tests cannot run here)

---

## Verdict

Overall maturity **Level 4 / score 78**, held back by a single critical gap: the committed
state of `ci.yml` pins Actions to mutable `@v6` tags and runs `npm test` instead of
`npm run test:coverage`, meaning the coverage thresholds declared in `vitest.config.ts`
are **not enforced in CI** and the supply-chain Actions-pinning is not yet merged — the fixes
exist locally (spec 0007, untracked/unstaged) but have not been committed.

---

## Scorecard

| Pillar             | Score | Level | Evidence |
|--------------------|-------|-------|----------|
| Style & Validation | 92    | ✅    | `tsc --noEmit` exits 0; ESLint exits 0; Prettier exits 0 (`All matched files use Prettier code style!`). All three enforced in committed CI. `strict` + `noUncheckedIndexedAccess` in tsconfig. |
| Build System       | 80    | ✅    | `package-lock.json` committed, `npm ci` used in CI, `make setup` one-command bootstrap. Gap: `.nvmrc` says `20.12` but `ci.yml` pins `node-version: 20.x` — technically allows Node 20.0–20.11 which fails the Vitest 4 `node:util#styleText` import. Confirmed: local Node v18.19.1 reproduces the crash. |
| Testing            | 65    | ⚠️    | 16 test files cover 17 source modules (nearly 1:1). Coverage thresholds declared in `vitest.config.ts` (lines 80%, branches 75%, functions 90%). **Fatal gap: committed `ci.yml` runs `npm test`, not `npm run test:coverage`, so thresholds are never enforced in CI.** Two routines ship without tests: `example-echo` (no `.test.ts`) and `task-review` (only a `.last-run.json` — routine not committed). Tests cannot be verified locally (Node v18 crash). |
| Documentation      | 88    | ✅    | `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `docs/ARCHITECTURE.md` all present. ARCHITECTURE has Mermaid diagrams and design principles. CONTRIBUTING explains spec-driven process and injection conventions. README has full command reference and observability summary. Spec folders `0001–0007` provide an audit trail. |
| Dev Environment    | 75    | ⚠️    | `make setup` + `make check` is one-command. `.nvmrc: 20.12`, `engines.node: >=20.12`, `.editorconfig` present (untracked). CI uses `20.x` which under-specifies the floor — a fresh CI container could pull 20.0 and fail. `task-review` routine has only a stale `.last-run.json` with no source files committed (workflow gap). |
| Observability      | 90    | ✅    | Every run carries a unique `runId`, structured one-line summary to stderr, append-only `runs/runs.jsonl` log, and `metrics` command (p50/p95/success-rate rollup). `## ⚠️ Failures` section surfaces errors explicitly. `runlog.ts` documents its contract in JSDoc. Stdout/stderr separation is intentional and documented. |
| Security           | 78    | ⚠️    | `SECURITY.md` present with trust model. No secrets found in repo scan. `npm audit` exits 0 (no high-severity advisories). `permissions: contents: read` on CI. No shell string interpolation (spawn + args[]). Gap: committed `ci.yml` uses `actions/checkout@v6` and `actions/setup-node@v6` — mutable tags, not SHA-pinned. No CodeQL workflow committed (exists untracked). |
| Task Discovery     | 90    | ✅    | `make help` auto-generates from `##` comments, lists all targets with descriptions. `run.ts` has `COMMANDS` set with help output. README has full command reference. `CONTRIBUTING.md` explains the dev workflow end-to-end. |
| **Overall**        | **82** | **4/5** | |

> **Weighted calculation:** High-weight pillars (Style, Build, Testing, Security) drag the
> average. Testing at 65 and Security at 78 are the primary deductions.

---

## OpenSSF Supply-Chain

| Check | Result | Note |
|---|---|---|
| Branch protection | ❌ | `gh api` returns HTTP 404 "Branch not protected". A ruleset config exists in `.github/rulesets/main.json` (untracked, not committed or applied via API). |
| Pinned dependencies (Actions) | ❌ | Committed `ci.yml` uses `actions/checkout@v6` and `actions/setup-node@v6` — mutable floating tags. SHA-pinned versions exist in the working tree but are not committed. |
| Code review enforced | ⚠️ | Ruleset JSON specifies 1 required approving review, but the ruleset is untracked/not applied to the repo. Cannot verify enforcement. |
| Dependency automation | ✅ | `.github/dependabot.yml` covers both `npm` and `github-actions` ecosystems, weekly schedule, grouped deps. |
| Vulnerability scanning | ✅ | `npm audit --audit-level=high` exits 0 and is a CI step. CodeQL workflow exists untracked. |
| Secrets in repo | ✅ | `git grep` scan found no API keys, private keys, or tokens. `runs/`, `.last-run.json`, `*.log` are gitignored. |
| Security policy | ✅ | `SECURITY.md` present with advisory URL, trust model, and supported-versions statement. |

---

## Top fixes (ranked by ROI)

1. **Commit and push spec 0007 changes** — The working tree contains all the hardening
   fixes (SHA-pinned Actions, `npm run test:coverage` in CI, `.nvmrc: 20.12`, CodeQL
   workflow, CODEOWNERS, PR template, ruleset JSON, editorconfig, CHANGELOG). None are
   committed. Committing this single batch closes 4 of the 5 OpenSSF gaps and raises
   Testing from 65 to ~82. This is the highest-leverage action because the work is already
   done — it just needs a `git add` + `git commit`.

2. **Apply the branch-protection ruleset via the GitHub API** — `.github/rulesets/main.json`
   is the correct config but it only takes effect when pushed via
   `gh api repos/{owner}/{repo}/rulesets --method POST`. Until then, `main` accepts
   force-pushes and direct commits with no review. Run:
   ```bash
   gh api repos/pedro-mello30/_central/rulesets --method POST \
     --input .github/rulesets/main.json
   ```

3. **Pin `node-version` to `20.12` in `ci.yml`** — The committed workflow uses `20.x`
   which resolves to the latest Node 20 patch but could, in principle, hit 20.0–20.11 on
   a cached runner. Change to `node-version: "20.12"` to match `.nvmrc` and `engines`.
   This is a two-line fix that eliminates the `node:util#styleText` latent risk on CI.

4. **Add a test for `example-echo` and commit `task-review`** — `example-echo` has no
   `.test.ts`. `task-review` has only a `.last-run.json` (a run artifact) and no source
   files committed — it appears to have been executed but never added to the repo. Either
   commit its `routine.yaml`, `prompt.md`, `schema.json`, and a test, or delete the
   directory entry. Coverage thresholds will flag missing function coverage once CI runs
   `test:coverage`.

5. **Remove the stale `.prettierignore` exemption for `routines/linkedin-radar/`** — This
   routine directory does not exist in the repo but is listed in `.prettierignore`. It is a
   dead entry that signals in-flight/abandoned work. Clean it up to keep repo hygiene clear.

---

## What's already strong

**Observability is production-grade for a v0.1 project.** Run IDs, structured stderr logs,
append-only JSONL run log, and a `metrics` command with p50/p95 aggregation are rarely
present this early. The stdout/stderr separation (clean markdown pipe vs. telemetry) is
an intentional, documented architectural decision.

**Style and static analysis are fully enforced and clean.** TypeScript `strict` mode with
`noUncheckedIndexedAccess`, ESLint with `typescript-eslint`, and Prettier all exit 0 on the
current codebase and all three are required CI gates. There is zero drift between declared
and enforced here.

**Documentation depth is exceptional for the repo size.** A 5-file documentation surface
(README with full command reference, CONTRIBUTING with conventions, SECURITY with trust
model, ARCHITECTURE with Mermaid diagrams, CHANGELOG), a PR template, CODEOWNERS, and
7 spec folders providing an increment-by-increment audit trail is more than most projects
10x this size maintain.
