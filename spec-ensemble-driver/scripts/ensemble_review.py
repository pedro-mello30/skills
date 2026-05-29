#!/usr/bin/env python3
"""Fan one spec-section design prompt out to the ensemble and collect proposals.

Each provider gets the *same* prompt: the full text of the target spec section
plus surrounding spec context, and is asked to propose how to implement that
section. The point of using three different model families is diversity — we
want genuinely different designs to choose between, not a consensus blur.

Usage:
    python3 ensemble_review.py --spec specs/0003-self-healing-runtime/spec.md \
        --section "4.6" --out proposals.json
    python3 ensemble_review.py --spec ... --section "4.6" --mock-dir evals/fixtures

The output JSON is consumed by weqs_score.py.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

import llm_providers as lp

PROPOSAL_PROMPT = """\
You are one member of an ensemble of models proposing how to implement a single \
section of a spec-driven-development document. Another process will score every \
proposal on a rubric (completeness, clarity, testability, consistency, \
specificity, feasibility) and implement only the winner.

Produce a concrete implementation proposal for the TARGET SECTION below. Be \
specific and self-contained. Explicitly state: the outcomes, what is in and out \
of scope, the constraints you are honoring, any prior decisions you are building \
on, a task breakdown, and the verification criteria that prove it works. Prefer \
measurable, testable assertions over prose. Do not leave TBDs.

=== SPEC CONTEXT (surrounding document) ===
{context}

=== TARGET SECTION (§{section}) ===
{section_text}

Now write your implementation proposal for §{section}.
"""


def extract_section(spec_text, section):
    """Return (section_text, context) for a §-numbered heading like '4.6' or '7'.

    Matches a markdown heading whose number equals `section` (e.g. '### 4.6 ...'),
    and captures everything up to the next heading at the same-or-shallower depth.
    `context` is a trimmed window of the whole doc so the model sees surroundings.
    """
    lines = spec_text.splitlines()
    sec_re = re.compile(r"^(#{1,6})\s+" + re.escape(section) + r"(?:\.\s|\s|\.$)")
    start = None
    start_depth = None
    for i, line in enumerate(lines):
        m = sec_re.match(line)
        if m:
            start = i
            start_depth = len(m.group(1))
            break
    if start is None:
        raise SystemExit(
            f"Section §{section} not found. Headings present:\n  "
            + "\n  ".join(l for l in lines if re.match(r"^#{1,6}\s+\d", l))
        )
    end = len(lines)
    heading_re = re.compile(r"^(#{1,6})\s")
    for j in range(start + 1, len(lines)):
        m = heading_re.match(lines[j])
        if m and len(m.group(1)) <= start_depth:
            end = j
            break
    section_text = "\n".join(lines[start:end]).strip()

    # Context: document title/problem/goals (first ~120 lines) gives the model
    # the constitutional and architectural frame without dumping the whole spec.
    context = "\n".join(lines[: min(120, len(lines))]).strip()
    return section_text, context


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", required=True, help="Path to the spec markdown file")
    ap.add_argument("--section", required=True,
                    help="Section number, e.g. '4.6' or '7.2'")
    ap.add_argument("--out", default="proposals.json")
    ap.add_argument("--providers", default=",".join(lp.PROVIDERS),
                    help="Comma list subset of: " + ",".join(lp.PROVIDERS))
    ap.add_argument("--openai-model")
    ap.add_argument("--gemini-model")
    ap.add_argument("--openrouter-model")
    ap.add_argument("--mock-dir", help="Read fixtures instead of calling APIs")
    args = ap.parse_args(argv)

    providers = [p.strip() for p in args.providers.split(",") if p.strip()]
    model_override = {
        "openai": args.openai_model,
        "gemini": args.gemini_model,
        "openrouter": args.openrouter_model,
    }

    lp.require_keys(providers, mock_dir=args.mock_dir)

    with open(args.spec, "r", encoding="utf-8") as fh:
        spec_text = fh.read()
    section_text, context = extract_section(spec_text, args.section)
    prompt = PROPOSAL_PROMPT.format(
        context=context, section=args.section, section_text=section_text)

    proposals = []
    for provider in providers:
        res = lp.call(provider, prompt, model=model_override.get(provider),
                      kind="proposal", mock_dir=args.mock_dir)
        if res["error"]:
            print(f"[warn] {provider} failed: {res['error']}", file=sys.stderr)
        else:
            print(f"[ok]   {provider} ({res['model']}) "
                  f"{len(res['text'])} chars in {res['latency_ms']}ms",
                  file=sys.stderr)
        proposals.append(res)

    live = [p for p in proposals if not p["error"]]
    if not live:
        raise SystemExit("All providers failed — nothing to score.")

    out = {
        "spec": args.spec,
        "section": args.section,
        "section_text": section_text,
        "proposals": proposals,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print(f"Wrote {len(live)}/{len(proposals)} proposals -> {args.out}",
          file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except lp.ProviderError as exc:
        raise SystemExit(str(exc))
