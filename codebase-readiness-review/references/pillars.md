# Pillar Scoring Rubrics

Detailed guidance for each of the 8 pillars. Use these to calibrate scores consistently.
A score is only valid if you cite a specific observation from the repo.

---

## 1. Style & Validation (weight: high)

What to look for:
- Linter present and configured (ESLint, Ruff, golangci-lint, Clippy, etc.)
- Formatter configured (Prettier, Black, gofmt, rustfmt)
- Type-checker configured (tsc, mypy, pyright)
- **All three run and pass in CI** — config without CI enforcement is worth ~20 points less

Scoring:
- 90–100: linter + formatter + type-checker, all enforced in CI, all passing
- 70–89: two of three enforced, or all three present but not all passing
- 50–69: one enforced, or rules exist but are routinely suppressed
- 20–49: config exists but not enforced or largely ignored
- 0–19: no linting or formatting at all

Key evidence to cite: exit code of `npm run lint`, presence of `eslint.config.js`, whether
CI step says `npm run typecheck` vs just `npm test`.

---

## 2. Build System (weight: high)

What to look for:
- Lockfile committed and used (`npm ci`, not `npm install`)
- Runtime version pinned (`.nvmrc`, `.tool-versions`, `engines` field)
- One-command bootstrap (`make setup`, `./script/bootstrap`)
- Build/setup steps documented and match what CI does

Scoring:
- 90–100: lockfile + `npm ci`, toolchain version pinned and correct, one-command bootstrap
- 70–89: lockfile committed, version pinned but possibly incorrect (e.g. `20` vs `20.12`),
  setup documented
- 50–69: lockfile committed, version not pinned or CI uses a different version
- 20–49: no lockfile, or `npm install` in CI, or no documented setup
- 0–19: no reproducible build

**Watch for:** `.nvmrc: 20` when `engines.node: >=20.12` — a bare `20` can resolve to 20.0
which might break the toolchain. This is a build-system defect even if it looks like a doc issue.

---

## 3. Testing (weight: high)

What to look for:
- Tests exist and pass
- Coverage thresholds defined — AND **enforced in CI** (the most common gap)
- Test execution is isolated (side-effects injectable, no real network/DB in unit tests)
- New modules ship with tests (check CONTRIBUTING or recent PRs)

Scoring:
- 90–100: tests pass, coverage thresholds enforced *in CI*, injectable seams, co-located tests
- 70–89: tests pass, coverage configured but only checked locally, not in CI gate
- 50–69: tests pass, no coverage thresholds, or thresholds exist but not enforced
- 20–49: partial test coverage, some modules untested
- 0–19: no tests, or tests exist but don't pass

**The coverage trap:** `vitest.config.ts` defines thresholds, CI runs `npm test` not
`npm run test:coverage` → thresholds are declared but never enforced. Score this in the
50–69 range at best, regardless of how good the coverage numbers actually are.

---

## 4. Documentation (weight: medium)

What to look for:
- README: explains what the project does, how to start, how to contribute
- CONTRIBUTING.md: development setup, conventions, where new code belongs
- ARCHITECTURE.md or equivalent: enough for an agent to understand the structure
- Inline comments: only where WHY is non-obvious (over-commenting is also a smell)
- Changelog or release notes

Scoring:
- 90–100: README + CONTRIBUTING + ARCHITECTURE, all accurate and current; CHANGELOG seeded
- 70–89: README + CONTRIBUTING present; architecture derivable from code/comments
- 50–69: README only, or docs present but clearly stale
- 20–49: minimal README
- 0–19: no documentation

---

## 5. Dev Environment (weight: medium)

What to look for:
- One-command setup that actually works (test it if possible)
- Toolchain version constraints clear and correct
- `make help` or equivalent lists what's available
- No "works on my machine" setup (devcontainer or equivalent is a plus, not required)

Scoring:
- 90–100: one-command setup, correct version constraints, self-documenting `make help`
- 70–89: setup documented and mostly works; minor version ambiguity
- 50–69: setup partially documented; manual steps required
- 20–49: setup by tribal knowledge; not written down
- 0–19: no setup guidance

---

## 6. Observability (weight: medium)

What to look for (vary by project type):
- Structured output / logs (not just `console.log`)
- Run IDs or correlation IDs on operations
- Error surfacing: errors reported visibly, not swallowed
- Metrics or health commands (`make metrics`, `/health`, etc.)
- Failure modes are explicit in the output

Scoring:
- 90–100: structured logs with run IDs, errors never swallowed, operational metrics command
- 70–89: structured output, clear error reporting, no metrics
- 50–69: basic logging, some error swallowing, failures sometimes hidden
- 20–49: ad-hoc logging, errors sometimes silently ignored
- 0–19: no observability

---

## 7. Security (weight: high)

What to look for:
- No secrets in repo (scan git history)
- `SECURITY.md` with a vulnerability reporting path
- CI permissions are least-privilege (`permissions: contents: read`)
- `npm audit` or equivalent gates in CI (not just dev)
- GitHub Actions pinned to SHA (not floating `@v4` tags)
- No dangerous patterns: shell string interpolation for external CLI calls,
  unsanitized user input in commands, etc.

Scoring:
- 90–100: clean secret scan, SECURITY.md, least-privilege CI, audit gated, SHA-pinned Actions
- 70–89: clean secrets, SECURITY.md, audit gated — but Actions unpinned or CI over-permissioned
- 50–69: clean secrets, audit not CI-gated, or Actions floating tags
- 20–49: no SECURITY.md, audit not run, secrets may be present
- 0–19: secrets in repo, or critical vulnerabilities present

---

## 8. Task Discovery (weight: medium)

What to look for:
- Self-documenting entry point: `make help`, `--help` flags, `npm run` listing
- "What do I run?" is answerable without reading code
- Common operations (test, lint, run, build) have obvious commands
- New-contributor path is clear

Scoring:
- 90–100: `make help` lists everything; CLI has `--help`; CONTRIBUTING explains the loop
- 70–89: most operations documented; some tribal knowledge required
- 50–69: README lists commands but they're not discoverable from the repo root
- 20–49: you have to read the source to know what to run
- 0–19: no discoverable entrypoints
