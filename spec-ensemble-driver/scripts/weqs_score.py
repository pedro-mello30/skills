#!/usr/bin/env python3
"""Score every ensemble proposal with the Weighted Ensemble Quality Score (WEQS).

WEQS = sum(weight_i * dimension_i), each dimension 0-100, weights sum to 1.0.

    completeness  0.25   <- heuristic (6 SDD elements present)
    clarity       0.20   <- LLM judge   (ambiguity / TBDs / consistent terms)
    testability   0.20   <- heuristic (measurable verification criteria)
    consistency   0.15   <- LLM judge   (no conflicts, aligned with architecture)
    specificity   0.10   <- heuristic (in/out-of-scope boundaries explicit)
    feasibility   0.10   <- LLM judge   (implementable within constraints)

Hybrid by design: the three structural dimensions are deterministic and free;
the three judgment dimensions need a model. Every score carries a rationale and
the concrete evidence it was based on, so a human can audit the ranking.

Usage:
    python3 weqs_score.py --proposals proposals.json --out scored.json
    python3 weqs_score.py --proposals proposals.json --mock-dir evals/fixtures
"""

from __future__ import annotations

import argparse
import json
import re
import sys

import llm_providers as lp

WEIGHTS = {
    "completeness": 0.25, "clarity": 0.20, "testability": 0.20,
    "consistency": 0.15, "specificity": 0.10, "feasibility": 0.10,
}
HEURISTIC_DIMS = ("completeness", "testability", "specificity")
JUDGE_DIMS = ("clarity", "consistency", "feasibility")

# --- Heuristic scorers ------------------------------------------------------
# Each returns (score_0_100, evidence_list). Heuristics are deliberately simple
# and explainable; the evidence list is what a human reads to trust the number.

SDD_ELEMENTS = {
    "outcomes": r"\b(outcome|goal|result|deliverable|achieve)s?\b",
    "scope_boundaries": r"\b(in[ -]scope|out[ -]of[ -]scope|boundar|non[ -]goal)",
    "constraints": r"\b(constraint|must not|cannot|limit|invariant|honor)",
    "prior_decisions": r"\b(spec \d|§\d|prior|existing|builds on|extends|already)",
    "task_breakdown": r"(^\s*[-*]\s|\b(step|task|phase)s?\b|^\s*\d+\.)",
    "verification": r"\b(verif|test|acceptance|assert|measur|criteri|prove)",
}


def score_completeness(text):
    low = text.lower()
    present, evidence = 0, []
    for name, pat in SDD_ELEMENTS.items():
        if re.search(pat, low, re.MULTILINE):
            present += 1
            evidence.append(f"present: {name}")
        else:
            evidence.append(f"MISSING: {name}")
    return round(100 * present / len(SDD_ELEMENTS), 1), evidence


def score_testability(text):
    low = text.lower()
    assertions = len(re.findall(r"\b(must|shall|will|verif|assert|test)\b", low))
    numbers = len(re.findall(r"\b\d+\s*(ms|s|%|chars?|bytes?|events?)\b", low))
    accept_refs = len(re.findall(r"§\s?7|acceptance|test case", low))
    raw = min(100, assertions * 6 + numbers * 8 + accept_refs * 10)
    evidence = [f"{assertions} obligation words", f"{numbers} measurable quantities",
                f"{accept_refs} explicit test/acceptance references"]
    return float(raw), evidence


def score_specificity(text):
    low = text.lower()
    in_scope = len(re.findall(r"\bin[ -]scope\b", low))
    out_scope = len(re.findall(r"\b(out[ -]of[ -]scope|non[ -]goal|excluded?)\b", low))
    explicit = len(re.findall(r"\b(specifically|exactly|precisely|only|never)\b", low))
    raw = min(100, in_scope * 25 + out_scope * 25 + explicit * 8)
    evidence = [f"{in_scope} in-scope markers", f"{out_scope} out-of-scope markers",
                f"{explicit} explicit-boundary words"]
    return float(raw), evidence


HEURISTICS = {
    "completeness": score_completeness,
    "testability": score_testability,
    "specificity": score_specificity,
}

# --- LLM judge --------------------------------------------------------------

JUDGE_PROMPT = """\
You are a strict spec-quality judge. Score the PROPOSAL on exactly three \
dimensions, each 0-100. Return ONLY valid JSON, no prose around it:

{{"clarity": {{"score": <int>, "rationale": "<one sentence>", "evidence": "<quote or specific observation>"}},
 "consistency": {{"score": <int>, "rationale": "...", "evidence": "..."}},
 "feasibility": {{"score": <int>, "rationale": "...", "evidence": "..."}}}}

Definitions:
- clarity: unambiguous language, no TBDs, consistent terminology.
- consistency: no internal conflicts; aligned with the spec context and architecture.
- feasibility: implementable within the stated constraints.

=== SPEC CONTEXT ===
{section_text}

=== PROPOSAL ===
{proposal}
"""


def parse_judge_json(raw):
    """Pull the JSON object out of a judge reply that may be fenced or chatty."""
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        raise ValueError("no JSON object in judge reply")
    return json.loads(m.group(0))


def judge_proposal(proposal_text, section_text, judge_provider, mock_dir,
                   judge_model=None):
    prompt = JUDGE_PROMPT.format(section_text=section_text[:6000],
                                 proposal=proposal_text[:8000])
    res = lp.call(judge_provider, prompt, model=judge_model, kind="judge",
                  mock_dir=mock_dir)
    if res["error"]:
        # A dead judge shouldn't crash scoring; record a neutral 0 with the error
        # as evidence so the human sees exactly what happened.
        return {d: {"score": 0.0, "rationale": "judge call failed",
                    "evidence": res["error"]} for d in JUDGE_DIMS}
    parsed = parse_judge_json(res["text"])
    out = {}
    for d in JUDGE_DIMS:
        cell = parsed.get(d, {})
        out[d] = {
            "score": float(cell.get("score", 0)),
            "rationale": cell.get("rationale", ""),
            "evidence": cell.get("evidence", ""),
        }
    return out


def score_one(proposal, section_text, judge_provider, mock_dir, judge_model):
    text = proposal["text"]
    dims = {}
    for d, fn in HEURISTICS.items():
        score, evidence = fn(text)
        dims[d] = {"score": score, "rationale": f"heuristic: {d}",
                   "evidence": evidence}
    dims.update(judge_proposal(text, section_text, judge_provider, mock_dir,
                               judge_model))
    weqs = round(sum(WEIGHTS[d] * dims[d]["score"] for d in WEIGHTS), 2)
    return {"provider": proposal["provider"], "model": proposal["model"],
            "weqs": weqs, "dimensions": dims}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--proposals", required=True, help="Output of ensemble_review.py")
    ap.add_argument("--out", default="scored.json")
    ap.add_argument("--judge-provider", default="openai", choices=lp.PROVIDERS,
                    help="Which provider scores the LLM-judged dimensions")
    ap.add_argument("--judge-model", help="Override the judge model")
    ap.add_argument("--mock-dir", help="Read fixtures instead of calling APIs")
    args = ap.parse_args(argv)

    with open(args.proposals, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    section_text = data.get("section_text", "")

    if not args.mock_dir:
        lp.require_keys([args.judge_provider], mock_dir=args.mock_dir)

    scored = []
    for proposal in data["proposals"]:
        if proposal["error"]:
            continue  # dead provider already warned about upstream
        scored.append(score_one(proposal, section_text, args.judge_provider,
                                 args.mock_dir, args.judge_model))

    if not scored:
        raise SystemExit("No live proposals to score.")

    scored.sort(key=lambda s: s["weqs"], reverse=True)
    winner = scored[0]
    runner_up = scored[1]["weqs"] if len(scored) > 1 else None
    margin = round(winner["weqs"] - runner_up, 2) if runner_up is not None else None

    result = {
        "spec": data.get("spec"), "section": data.get("section"),
        "weights": WEIGHTS,
        "winner": {"provider": winner["provider"], "model": winner["model"],
                   "weqs": winner["weqs"], "margin_over_runner_up": margin},
        "ranking": scored,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    # Human-readable ranking table to stderr so the caller sees it immediately.
    print(f"\nWEQS ranking for §{data.get('section')}:", file=sys.stderr)
    for rank, s in enumerate(scored, 1):
        flag = "  <-- winner" if rank == 1 else ""
        print(f"  {rank}. {s['provider']:<11} {s['model']:<28} "
              f"WEQS={s['weqs']:>6}{flag}", file=sys.stderr)
    if margin is not None and margin < 3:
        print(f"  [note] margin {margin} is thin — proposals are close; "
              "consider reading both before implementing.", file=sys.stderr)
    print(f"Wrote -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except lp.ProviderError as exc:
        raise SystemExit(str(exc))
