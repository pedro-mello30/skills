# skills

Versioned home for my Claude Code skills. Each top-level directory is one skill
(a `SKILL.md` plus its scripts/references/evals). This repo is the source of
truth; installed copies under `~/.claude/skills/` are deployments of these.

## Skills

| Skill | What it does |
|-------|--------------|
| [`spec-ensemble-driver`](spec-ensemble-driver/) | Drives spec-driven development one § at a time: fans each section to an ensemble (OpenAI/Gemini/OpenRouter), scores with WEQS, re-ranks + WEQS-gated refinement, implements the adopted proposal, checkpoints. |

## Secrets

API keys live in a per-skill `.env` (gitignored, `chmod 600`). They are **never**
committed. Copy `<skill>/.env.example` → `<skill>/.env` on each machine and fill
in keys. The scripts auto-load `.env`; a real exported env var still overrides it.

## Versioning

Per-skill versions are tracked with git tags namespaced by skill:

```bash
git tag spec-ensemble-driver/v0.1.0
git tag -l 'spec-ensemble-driver/*'      # list a skill's versions
git show spec-ensemble-driver/v0.1.0     # inspect a release
```

Cut a new version when a skill's behavior changes meaningfully. Keep a short
changelog note in the skill's own directory if it grows complex.

## Deploying a skill to Claude Code

```bash
rsync -a --exclude='.env' --exclude='__pycache__' \
  spec-ensemble-driver ~/.claude/skills/
# then create ~/.claude/skills/spec-ensemble-driver/.env from .env.example
```
