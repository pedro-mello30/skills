#!/usr/bin/env python3
"""Stage 2: comparative re-rank + WEQS-gated refinement of ensemble proposals.

The pointwise WEQS pass (weqs_score.py) judges each proposal in isolation, which
under-discriminates and is gameable by keyword density. This stage adds the
second half of a retrieve-then-rerank pipeline:

  1. Listwise re-rank — one strong model sees ALL proposals + their WEQS
     dimension breakdowns and ranks them comparatively (the signal pointwise
     scoring throws away).
  2. RRF fusion — fuse the pointwise-WEQS ranking and the listwise ranking with
     Reciprocal Rank Fusion (no score calibration needed) to pick the leader.
  3. Critique-revise — produce one improved candidate from the leader, using the
     losing proposals' best ideas and the leader's weakest WEQS dimensions as
     the critique material.
  4. WEQS-gated adoption — re-score the revision and adopt it ONLY IF it strictly
     beats the leader on weighted WEQS AND does not regress consistency (the
     "no constitutional/architectural conflict" guard). Otherwise keep the
     leader. This makes quality monotonic: a worse revision is auto-rejected.

Usage:
    python3 rerank.py --proposals proposals.json --scored scored.json \
        --out reranked.json [--mock-dir evals/fixtures] [--no-refine]
"""

from __future__ import annotations

import argparse
import json
import sys

import llm_providers as lp
import weqs_score

RRF_K = 60  # standard Reciprocal Rank Fusion constant

LISTWISE_PROMPT = """\
You are re-ranking competing implementation proposals for one spec section. You \
see every proposal AND its pointwise WEQS dimension scores. Judge them \
COMPARATIVELY — relative quality is what matters, not absolute scores. Weight the \
high-importance dimensions most: completeness (0.25), clarity (0.20), \
testability (0.20). Return ONLY JSON:

{{"ranking": ["<provider>", "<provider>", ...], "rationale": "<two sentences on why the top proposal beats the rest>"}}

=== SPEC SECTION ===
{section_text}

=== PROPOSALS WITH WEQS BREAKDOWN ===
{blocks}
"""

REVISE_PROMPT = """\
You are improving the leading implementation proposal for a spec section. Produce \
a REVISED proposal that fixes the leader's weakest dimensions and folds in the \
best ideas from the alternatives — WITHOUT introducing any conflict with the spec \
context or its constitutional constraints. Keep everything the leader got right. \
Be concrete and testable; state outcomes, in/out-of-scope, constraints, prior \
decisions, task breakdown, and measurable verification criteria. No TBDs.

=== SPEC SECTION ===
{section_text}

=== LEADER (weakest WEQS dimensions: {weak_dims}) ===
{leader}

=== ALTERNATIVE PROPOSALS (mine for good ideas) ===
{alternatives}

Now write the single improved proposal.
"""


def rrf_fuse(rankings):
    """rankings: list of ordered provider lists. Returns {provider: rrf_score}."""
    scores = {}
    for order in rankings:
        for rank, provider in enumerate(order, start=1):
            scores[provider] = scores.get(provider, 0.0) + 1.0 / (RRF_K + rank)
    return scores


def weakest_dims(scored_entry, n=2):
    dims = scored_entry["dimensions"]
    return [d for d, _ in sorted(dims.items(), key=lambda kv: kv[1]["score"])[:n]]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--proposals", required=True)
    ap.add_argument("--scored", required=True)
    ap.add_argument("--out", default="reranked.json")
    ap.add_argument("--rerank-provider", default="openai", choices=lp.PROVIDERS)
    ap.add_argument("--rerank-model")
    ap.add_argument("--reviser-provider", default="openai", choices=lp.PROVIDERS)
    ap.add_argument("--reviser-model")
    ap.add_argument("--judge-provider", default="openai", choices=lp.PROVIDERS,
                    help="Provider that re-scores the revision (WEQS judged dims)")
    ap.add_argument("--judge-model")
    ap.add_argument("--no-refine", action="store_true",
                    help="Design-1 mode: re-rank only, skip the refinement pass")
    ap.add_argument("--mock-dir")
    args = ap.parse_args(argv)

    with open(args.proposals) as fh:
        pdata = json.load(fh)
    with open(args.scored) as fh:
        sdata = json.load(fh)
    section_text = pdata.get("section_text", "")
    text_by_provider = {p["provider"]: p["text"]
                        for p in pdata["proposals"] if not p["error"]}
    scored_by_provider = {s["provider"]: s for s in sdata["ranking"]}

    if not args.mock_dir:
        need = {args.rerank_provider, args.judge_provider}
        if not args.no_refine:
            need.add(args.reviser_provider)
        lp.require_keys(sorted(need), mock_dir=args.mock_dir)

    # --- 1. Listwise re-rank --------------------------------------------------
    blocks = []
    for s in sdata["ranking"]:
        dims = "; ".join(f"{d}={s['dimensions'][d]['score']}"
                         for d in weqs_score.WEIGHTS)
        blocks.append(f"[{s['provider']}] WEQS={s['weqs']} ({dims})\n"
                      f"{text_by_provider.get(s['provider'], '')[:2500]}")
    res = lp.call(args.rerank_provider,
                  LISTWISE_PROMPT.format(section_text=section_text[:5000],
                                         blocks="\n\n".join(blocks)),
                  model=args.rerank_model, kind="rerank", mock_dir=args.mock_dir)
    pointwise_order = [s["provider"] for s in sdata["ranking"]]
    if res["error"]:
        print(f"[warn] listwise re-rank failed ({res['error']}); "
              "falling back to pointwise order.", file=sys.stderr)
        listwise = {"ranking": pointwise_order,
                    "rationale": "listwise unavailable; pointwise order used"}
    else:
        listwise = weqs_score.parse_judge_json(res["text"])
        # keep only known providers, append any the model dropped
        listwise["ranking"] = [p for p in listwise.get("ranking", [])
                               if p in scored_by_provider] or pointwise_order
        for p in pointwise_order:
            if p not in listwise["ranking"]:
                listwise["ranking"].append(p)

    # --- 2. RRF fusion --------------------------------------------------------
    rrf = rrf_fuse([pointwise_order, listwise["ranking"]])
    leader = max(rrf, key=rrf.get)
    leader_scored = scored_by_provider[leader]

    result = {
        "spec": sdata.get("spec"), "section": sdata.get("section"),
        "pointwise_ranking": pointwise_order,
        "listwise_ranking": listwise,
        "rrf": {"k": RRF_K, "scores": {p: round(v, 6) for p, v in rrf.items()},
                "leader": leader},
    }

    if args.no_refine:
        result["final_choice"] = {
            "source": leader, "provider": leader, "weqs": leader_scored["weqs"],
            "text": text_by_provider[leader], "adopted": "leader"}
        _write(args, result, leader_scored["weqs"], None)
        return

    # --- 3. Critique-revise ---------------------------------------------------
    weak = weakest_dims(leader_scored)
    alts = "\n\n".join(f"[{p}]\n{t[:2000]}" for p, t in text_by_provider.items()
                       if p != leader)
    rev = lp.call(args.reviser_provider,
                  REVISE_PROMPT.format(section_text=section_text[:5000],
                                       weak_dims=", ".join(weak),
                                       leader=text_by_provider[leader][:4000],
                                       alternatives=alts),
                  model=args.reviser_model, kind="revision", mock_dir=args.mock_dir)
    if rev["error"]:
        print(f"[warn] revision failed ({rev['error']}); keeping leader.",
              file=sys.stderr)
        result["refinement"] = {"adopted": "leader",
                                "reason": f"revision call failed: {rev['error']}"}
        result["final_choice"] = {"source": leader, "provider": leader,
                                  "weqs": leader_scored["weqs"],
                                  "text": text_by_provider[leader],
                                  "adopted": "leader"}
        _write(args, result, leader_scored["weqs"], None)
        return

    # --- 4. WEQS-gated adoption ----------------------------------------------
    rev_proposal = {"provider": "revision",
                    "model": rev["model"], "text": rev["text"], "error": None}
    rev_scored = weqs_score.score_one(rev_proposal, section_text,
                                      args.judge_provider, args.mock_dir,
                                      args.judge_model)
    lead_cons = leader_scored["dimensions"]["consistency"]["score"]
    rev_cons = rev_scored["dimensions"]["consistency"]["score"]
    improves = rev_scored["weqs"] > leader_scored["weqs"]
    no_conflict = rev_cons >= lead_cons
    adopt = improves and no_conflict

    reason = (f"revision WEQS {rev_scored['weqs']} "
              f"{'>' if improves else '<='} leader {leader_scored['weqs']}; "
              f"consistency {rev_cons} {'>=' if no_conflict else '<'} "
              f"leader {lead_cons}")
    result["refinement"] = {
        "reviser": f"{args.reviser_provider}:{rev['model']}",
        "weak_dims_targeted": weak,
        "leader_weqs": leader_scored["weqs"], "revision_weqs": rev_scored["weqs"],
        "leader_consistency": lead_cons, "revision_consistency": rev_cons,
        "adopted": "revision" if adopt else "leader", "reason": reason,
        "revision_dimensions": rev_scored["dimensions"],
    }
    if adopt:
        result["final_choice"] = {"source": "revision",
                                  "provider": f"{args.reviser_provider} (refined from {leader})",
                                  "weqs": rev_scored["weqs"], "text": rev["text"],
                                  "adopted": "revision"}
    else:
        result["final_choice"] = {"source": leader, "provider": leader,
                                  "weqs": leader_scored["weqs"],
                                  "text": text_by_provider[leader],
                                  "adopted": "leader"}
    _write(args, result, result["final_choice"]["weqs"], rev_scored["weqs"])


def _write(args, result, final_weqs, rev_weqs):
    with open(args.out, "w") as fh:
        json.dump(result, fh, indent=2)
    fc = result["final_choice"]
    print(f"\nRe-rank for §{result['section']}:", file=sys.stderr)
    print(f"  RRF leader: {result['rrf']['leader']}", file=sys.stderr)
    if "refinement" in result:
        r = result["refinement"]
        print(f"  refinement: leader={r.get('leader_weqs', final_weqs)} "
              f"revision={r.get('revision_weqs','-')} -> adopted {r['adopted']}",
              file=sys.stderr)
        print(f"    {r['reason']}", file=sys.stderr)
    print(f"  FINAL: {fc['adopted']} ({fc['provider']}) WEQS={fc['weqs']}",
          file=sys.stderr)
    print(f"Wrote -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except lp.ProviderError as exc:
        raise SystemExit(str(exc))
