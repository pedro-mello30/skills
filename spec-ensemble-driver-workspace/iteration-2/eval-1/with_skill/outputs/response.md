# Spec Ensemble Review — §4.6 Idempotency declaration

## Result: Blocked — missing API keys

The ensemble run was attempted against §4.6 ("Idempotency declaration") of
`specs/0003-self-healing-runtime/spec.md` with all three API keys stripped from
both the shell environment and the `.env` file (`WEQS_ENV_FILE=/dev/null`).

The script `ensemble_review.py` failed immediately with:

```
Missing required API key(s): OPENAI_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY.
Export them, or pass --mock-dir to run offline against fixtures.
```

Exit code: 1

## What the skill requires

Per the skill's prerequisite contract, three keys are needed:

| Variable            | Provider    |
|---------------------|-------------|
| `OPENAI_API_KEY`    | OpenAI      |
| `GEMINI_API_KEY`    | Google Gemini |
| `OPENROUTER_API_KEY`| OpenRouter  |

## How to unblock

Set the keys in the skill's `.env` file (copy from `.env.example`):

```bash
cp ~/.claude/skills/spec-ensemble-driver/.env.example \
   ~/.claude/skills/spec-ensemble-driver/.env
chmod 600 ~/.claude/skills/spec-ensemble-driver/.env
# Edit the file and fill in your three API keys
```

Then re-run:

```bash
python3 ~/.claude/skills/spec-ensemble-driver/scripts/ensemble_review.py \
  --spec /home/pedro/Projetos/OS/specs/0003-self-healing-runtime/spec.md \
  --section "4.6" \
  --out /tmp/ensemble/4.6/proposals.json
```

Alternatively, to run offline without spending tokens, use the mock fixtures
that ship with the skill:

```bash
python3 ~/.claude/skills/spec-ensemble-driver/scripts/ensemble_review.py \
  --spec /home/pedro/Projetos/OS/specs/0003-self-healing-runtime/spec.md \
  --section "4.6" \
  --out /tmp/ensemble/4.6/proposals.json \
  --mock-dir ~/.claude/skills/spec-ensemble-driver/evals/fixtures
```

## Why this is the correct outcome

The skill's design deliberately fails loudly on missing keys — it names the
exact variables and stops rather than fabricating proposals or silently
degrading. This is the correct behavior. The task constraint also explicitly
prohibits falling back to `--mock-dir` since a live run was requested. The
only correct action is to surface the missing keys to the user.
