#!/usr/bin/env python3
"""Score and rank codebase-improvement candidates with the IQS formula.

IQS (Improvement Quality Score) makes the *arithmetic* of prioritization
deterministic and auditable. The judgment — estimating each dimension — is the
caller's; this script only turns those estimates into a reproducible ranking, the
same discipline spec-ensemble-driver applies with WEQS.

Input JSON: a list of candidate objects, each with:
    title        (str)            short name
    why          (str, optional)  one-line rationale, echoed into the table
    impact       (0..10)          value delivered if done           [benefit]
    reach        (0..10)          how much of the system it touches  [benefit]
    alignment    (0..10)          fit with constitution / roadmap    [benefit]
    effort       (0..10)          cost to build                      [cost]
    risk         (0..10)          chance of regression / unknowns    [cost]
    confidence   (0.0..1.0)       how sure the estimates are     [multiplier]

IQS = confidence * normalize( wI*impact + wR*reach + wA*alignment
                              - wE*effort - wK*risk )  -> scaled to 0..100

Weights are configurable; defaults below. Costs subtract, so a cheap safe win
outranks an expensive risky one of equal benefit, and confidence honestly
discounts ideas you're unsure about.

Dependency-free (stdlib only). Outputs ranked JSON and prints a markdown table.
"""

import argparse
import json
import sys

# Default dimension weights. Benefits add, costs subtract.
DEFAULT_WEIGHTS = {
    "impact": 3.0,
    "reach": 1.5,
    "alignment": 2.0,
    "effort": 2.0,   # cost
    "risk": 1.5,     # cost
}

BENEFITS = ("impact", "reach", "alignment")
COSTS = ("effort", "risk")
REQUIRED = BENEFITS + COSTS + ("confidence",)


def _num(cand, key, lo, hi):
    if key not in cand:
        raise ValueError(f"candidate {cand.get('title', '?')!r} missing '{key}'")
    try:
        v = float(cand[key])
    except (TypeError, ValueError):
        raise ValueError(f"candidate {cand.get('title', '?')!r}: '{key}' not a number")
    if not (lo <= v <= hi):
        raise ValueError(
            f"candidate {cand.get('title', '?')!r}: '{key}'={v} out of range [{lo},{hi}]"
        )
    return v


def raw_score(cand, weights):
    s = 0.0
    for k in BENEFITS:
        s += weights[k] * _num(cand, k, 0, 10)
    for k in COSTS:
        s -= weights[k] * _num(cand, k, 0, 10)
    return s


def score_all(candidates, weights):
    """Compute IQS for every candidate, normalized across the batch to 0..100.

    Normalization is relative to the theoretical min/max achievable given the
    weights, so scores are stable across runs (not dependent on which candidates
    happen to be in the batch).
    """
    max_raw = sum(weights[k] * 10 for k in BENEFITS)
    min_raw = -sum(weights[k] * 10 for k in COSTS)
    span = max_raw - min_raw or 1.0

    scored = []
    for cand in candidates:
        conf = _num(cand, "confidence", 0.0, 1.0)
        r = raw_score(cand, weights)
        normalized = (r - min_raw) / span * 100.0  # 0..100 before confidence
        iqs = round(conf * normalized, 1)
        out = dict(cand)
        out["iqs"] = iqs
        out["_raw"] = round(r, 2)
        scored.append(out)

    scored.sort(key=lambda c: c["iqs"], reverse=True)
    return scored


def _bucket(v):
    return "low" if v <= 3 else "med" if v <= 6 else "high"


def markdown_table(scored):
    lines = [
        "| IQS  | Title | Why it matters | Effort/Risk | Conf |",
        "|------|-------|----------------|-------------|------|",
    ]
    for c in scored:
        why = (c.get("why", "") or "").replace("|", "\\|")
        lines.append(
            f"| {c['iqs']:>4} | {c['title']} | {why} | "
            f"{_bucket(c['effort'])} / {_bucket(c['risk'])} | "
            f"{c['confidence']:.2f} |"
        )
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Score/rank improvement candidates (IQS).")
    ap.add_argument("--in", dest="infile", required=True, help="candidates JSON (list)")
    ap.add_argument("--out", dest="outfile", help="ranked JSON output path")
    for k, w in DEFAULT_WEIGHTS.items():
        ap.add_argument(f"--w-{k}", type=float, default=w, help=f"weight for {k} (default {w})")
    args = ap.parse_args(argv)

    weights = {k: getattr(args, f"w_{k}") for k in DEFAULT_WEIGHTS}

    try:
        with open(args.infile) as f:
            candidates = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: could not read candidates: {e}", file=sys.stderr)
        return 2

    if not isinstance(candidates, list) or not candidates:
        print("error: input must be a non-empty JSON list of candidates", file=sys.stderr)
        return 2

    try:
        scored = score_all(candidates, weights)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    payload = {"weights": weights, "ranked": scored}
    if args.outfile:
        with open(args.outfile, "w") as f:
            json.dump(payload, f, indent=2)
        print(f"wrote {args.outfile}", file=sys.stderr)

    print(markdown_table(scored))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
