# Greptile-powered analysis (Phase 1 engine)

Phase 1 understands the codebase through **Greptile**, which indexes the repo and
answers natural-language questions with **cited sources** (file + line ranges).
Greptile owns indexing, retrieval, and synthesis; this skill owns *which
questions to ask* and *how to turn the cited answers into a scored ranking*. The
citations are the evidence the IQS rubric needs — a finding without a citation
can't be scored or acted on.

## Setup

1. Get a key at https://app.greptile.com → Settings → API Keys.
2. `cp .env.example .env` at the skill root, fill `GREPTILE_API_KEY`, `chmod 600 .env`.
3. GitHub access: the script uses `GITHUB_TOKEN` if set, else falls back to
   `gh auth token`. The repo must exist on GitHub and be pushed — Greptile indexes
   the remote, not your working tree, so **commit and push first** or recent local
   changes won't be seen.

The script fails loudly if `GREPTILE_API_KEY` is missing (names the variable and
stops). Never fabricate findings to work around a missing key — relay what to set.

## API contract (v2)

Base: `https://api.greptile.com/v2` · Auth: `Authorization: Bearer <key>` plus
`X-GitHub-Token: <gh token>`.

| Call | Method · Path | Notes |
|------|---------------|-------|
| Index | `POST /repositories` | body `{remote:"github", repository:"owner/name", branch, reload, notify}` |
| Status | `GET /repositories/{id}` | `id` = URL-encoded `github:branch:owner/name`; poll until `status == "COMPLETED"` |
| Query | `POST /query` | body `{messages:[{role,content}], repositories:[{remote,repository,branch}]}` → `{message, sources:[{filepath, linestart, lineend, ...}]}` |

`scripts/greptile_analyze.py` wraps all three (stdlib only). It auto-detects
`--repo`/`--branch` from the git remote, indexes (or `--skip-index`), runs the
query battery, and writes a findings JSON.

```bash
python3 ~/.claude/skills/improvement-driver/scripts/greptile_analyze.py \
  --out /tmp/improvement-driver/findings.json
# add --reload to force re-index after a push; --index-only to just index.
```

## The query battery

The default battery (in the script, override with `--queries PATH`) asks one
question per analysis axis, each demanding file:line citations:

- `spec-drift` — code that violates/under-enforces what the constitution & specs promise
- `unenforced-invariants` — guarantees stated in prose with no guard in code/tests
- `ripe-deferred` — TODO / "future spec" / stubs that now look ready to build
- `duplication` — logic repeated such that a fix could be missed in copies
- `test-gaps` — critical code with no test, or behavior asserted only in prose
- `fragile-error-paths` — missing/fragile error handling, silently swallowed errors

Tune the battery to the repo. For a library you might add an API-surface or
backward-compat question; for a service, a failure-mode or observability one. The
battery is the analysis's "lens" — editing it is the main way to steer Phase 1.

Override format (JSON):

```json
[
  {"id": "api-surface", "prompt": "Where is the public API inconsistent...? Cite each."}
]
```

## From findings to IQS candidates

`findings.json` has, per query, an `answer` and `sources` (citations). Read it and
distill **discrete** improvement candidates — one row per actionable change, not
one per query (a single query often surfaces several). For each candidate:

- `title` + `why` — from Greptile's answer.
- evidence — the `sources` file:line citations (keep them; they're the audit trail).
- the six IQS dimensions — your estimate, anchored on the cited evidence.

Then score with `scripts/score_improvements.py` and present the ranked checkpoint
(see SKILL.md Phase 1.3). Greptile found and evidenced the candidates; IQS makes
the prioritization auditable.

## Verifying Greptile's analysis is good (lightweight benchmark)

Don't take retrieval quality on faith. Keep a small ground-truth set of known real
findings for the repo (e.g. in `evals/greptile_groundtruth.json`: a finding plus
the file:line it should cite). After a run, check **recall** — did the battery
surface each known finding, and did its citations point at the right files? This
is a cheap, honest check of codebase understanding (recall over a labeled probe
set), far more relevant than borrowing a generation benchmark like SWE-bench that
measures fix-writing, not analysis-stage retrieval. When recall is low, the fix is
usually the battery wording or chunk of repo not indexed — not the scorer.
