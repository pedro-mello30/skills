# Live smoke test (optional, spends tokens)

The evals run in mock mode by default. To verify the real provider wiring end to
end, run this manually with keys set. It is gated so it never runs accidentally.

```bash
export OPENAI_API_KEY=...        # or unset providers you want to skip via --providers
export GEMINI_API_KEY=...
export OPENROUTER_API_KEY=...

cd ~/.claude/skills/spec-ensemble-driver/scripts
SPEC=~/Projetos/OS/specs/0003-self-healing-runtime/spec.md

# Gate: only proceed when explicitly opted in.
[ "$RUN_LIVE_API_TESTS" = "1" ] || { echo "set RUN_LIVE_API_TESTS=1 to run live"; exit 0; }

python3 ensemble_review.py --spec "$SPEC" --section "4.6" --out /tmp/live_proposals.json
python3 weqs_score.py --proposals /tmp/live_proposals.json --out /tmp/live_scored.json
```

What to check:
- All three providers return non-empty proposals (or the ones whose keys are set).
- A dead/missing provider degrades to a `[warn]` line, not a crash.
- WEQS produces a ranking with per-dimension evidence in `/tmp/live_scored.json`.
- Cost is one proposal call per provider + one judge call per live proposal.
