#!/usr/bin/env python3
"""Analyze a codebase with Greptile to surface improvement candidates.

Greptile indexes a GitHub repo and answers natural-language questions about it
with **cited sources** (file + line ranges). This script ensures the repo is
indexed, then runs a battery of "what's worth improving here?" queries and writes
the answers + citations to a findings file. The skill then turns those cited
findings into IQS candidates (see references/scoring.md).

Why this shape: the citations are the evidence the IQS rubric wants, and routing
every analysis question through one auditable battery keeps the analysis
reproducible instead of an ad-hoc chat.

Auth (loaded from env, or a `.env` at the skill root — a real env var wins):
  GREPTILE_API_KEY   required — your Greptile API key
  GITHUB_TOKEN       optional — falls back to `gh auth token` if unset

Fails loudly if the API key is missing — it names the variable and stops, rather
than fabricating findings. Dependency-free (stdlib only).

Usage:
  python3 greptile_analyze.py --repo owner/name --branch main \
      --out /tmp/improvement-driver/findings.json
  # --repo/--branch default to the current git remote + branch.
  # --queries PATH overrides the built-in battery (JSON: [{"id","prompt"}, ...]).
  # --index-only just indexes; --skip-index assumes it's already indexed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://api.greptile.com/v2"

# The analysis battery. Each query targets one of the skill's analysis axes and
# explicitly asks Greptile to cite file:line evidence, because a finding without
# a citation can't be scored or acted on. Override with --queries.
DEFAULT_QUERIES = [
    {
        "id": "spec-drift",
        "prompt": (
            "Compare the invariants, goals, and non-goals stated in the project's "
            "constitution and specs against the actual implementation. Where does "
            "the code violate, contradict, or fail to enforce something the docs "
            "promise? For each, cite the spec/doc location AND the relevant code."
        ),
    },
    {
        "id": "unenforced-invariants",
        "prompt": (
            "Identify invariants or guarantees described only in prose (specs, "
            "docstrings, comments) that have no corresponding enforcement in code "
            "or tests. For each, cite the prose claim and show the missing guard."
        ),
    },
    {
        "id": "ripe-deferred",
        "prompt": (
            "Find work marked deferred, TODO, FIXME, 'future spec', 'reserved for "
            "later', or stubbed pass-throughs that now appear ready to implement. "
            "Cite each location and say why it looks ripe."
        ),
    },
    {
        "id": "duplication",
        "prompt": (
            "Where is the same or near-identical logic implemented in multiple "
            "places, such that a fix in one could be missed in the others? Cite the "
            "duplicated locations."
        ),
    },
    {
        "id": "test-gaps",
        "prompt": (
            "Which core modules or critical functions lack test coverage, or have "
            "behavior asserted only in prose rather than in a test? Cite the code "
            "and the (missing) test."
        ),
    },
    {
        "id": "fragile-error-paths",
        "prompt": (
            "Where are there missing or fragile error paths, unhandled failure "
            "modes, or silently swallowed errors that could mask real problems? "
            "Cite each location."
        ),
    },
]


def _load_dotenv(skill_root: str) -> None:
    """Populate os.environ from <skill_root>/.env without overriding real vars."""
    path = os.environ.get("GREPTILE_ENV_FILE") or os.path.join(skill_root, ".env")
    if not os.path.isfile(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip("'").strip('"')
            os.environ.setdefault(key, val)


def _github_token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok
    try:
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=10
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _api_key() -> str:
    key = os.environ.get("GREPTILE_API_KEY")
    if not key:
        sys.exit(
            "error: GREPTILE_API_KEY is not set (checked environment and the "
            "skill's .env). Set it and retry; I will not fabricate findings."
        )
    return key


def _request(method: str, path: str, headers: dict, body: dict | None = None,
             timeout: int = 120) -> tuple[int, dict]:
    url = f"{API_BASE}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return e.code, payload


def _repo_id(remote: str, branch: str, repo: str) -> str:
    return urllib.parse.quote(f"{remote}:{branch}:{repo}", safe="")


def ensure_indexed(headers: dict, remote: str, repo: str, branch: str,
                   poll_timeout: int, reload: bool) -> None:
    rid = _repo_id(remote, branch, repo)
    status, body = _request("GET", f"/repositories/{rid}", headers)
    state = ((body or {}).get("status") or "").upper()
    if status == 200 and state == "COMPLETED" and not reload:
        print(f"index: {repo}@{branch} already COMPLETED", file=sys.stderr)
        return

    print(f"index: submitting {repo}@{branch} (reload={reload})", file=sys.stderr)
    sub_status, sub_body = _request(
        "POST", "/repositories", headers,
        {"remote": remote, "repository": repo, "branch": branch,
         "reload": reload, "notify": False},
    )
    if sub_status >= 400:
        sys.exit(f"error: indexing submit failed ({sub_status}): {sub_body}")

    deadline = time.time() + poll_timeout
    delay = 5
    while time.time() < deadline:
        status, body = _request("GET", f"/repositories/{rid}", headers)
        state = ((body or {}).get("status") or "").upper()
        print(f"index: status={state or status}", file=sys.stderr)
        if state == "COMPLETED":
            return
        if state in ("FAILED", "ERROR"):
            sys.exit(f"error: indexing failed: {body}")
        time.sleep(delay)
        delay = min(delay + 5, 30)
    sys.exit(f"error: indexing did not complete within {poll_timeout}s (last={state})")


def run_query(headers: dict, repos: list[dict], prompt: str) -> dict:
    status, body = _request(
        "POST", "/query", headers,
        {"messages": [{"role": "user", "content": prompt}], "repositories": repos},
        timeout=300,
    )
    if status >= 400:
        return {"error": f"query failed ({status})", "detail": body,
                "answer": "", "sources": []}
    # Response shape: {"message": str, "sources": [{filepath, linestart, lineend,...}]}
    answer = body.get("message") or body.get("content") or ""
    return {"answer": answer, "sources": body.get("sources", [])}


def main(argv=None) -> int:
    skill_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _load_dotenv(skill_root)

    ap = argparse.ArgumentParser(description="Analyze a repo with Greptile.")
    ap.add_argument("--repo", help="owner/name (default: from git remote)")
    ap.add_argument("--branch", help="branch (default: current branch)")
    ap.add_argument("--remote", default="github")
    ap.add_argument("--out", required=True, help="findings JSON output path")
    ap.add_argument("--queries", help="override battery: JSON [{id,prompt},...]")
    ap.add_argument("--index-only", action="store_true")
    ap.add_argument("--skip-index", action="store_true")
    ap.add_argument("--reload", action="store_true", help="force re-index")
    ap.add_argument("--poll-timeout", type=int, default=900)
    args = ap.parse_args(argv)

    repo = args.repo or _git_repo()
    branch = args.branch or _git_branch()
    if not repo:
        sys.exit("error: could not determine repo; pass --repo owner/name")

    key = _api_key()
    gh = _github_token()
    if not gh:
        print("warning: no GitHub token (GITHUB_TOKEN / gh auth token); "
              "private repos will fail to index.", file=sys.stderr)
    headers = {"Authorization": f"Bearer {key}"}
    if gh:
        headers["X-GitHub-Token"] = gh

    if not args.skip_index:
        ensure_indexed(headers, args.remote, repo, branch, args.poll_timeout, args.reload)
    if args.index_only:
        print("index-only: done", file=sys.stderr)
        return 0

    queries = DEFAULT_QUERIES
    if args.queries:
        with open(args.queries) as f:
            queries = json.load(f)

    repos = [{"remote": args.remote, "repository": repo, "branch": branch}]
    findings = []
    for q in queries:
        print(f"query: {q['id']}", file=sys.stderr)
        res = run_query(headers, repos, q["prompt"])
        findings.append({"id": q["id"], "prompt": q["prompt"], **res})

    payload = {"repo": repo, "branch": branch, "findings": findings}
    with open(args.out, "w") as f:
        json.dump(payload, f, indent=2)
    print(f"wrote {args.out} ({len(findings)} queries)", file=sys.stderr)
    return 0


def _git(*args) -> str | None:
    try:
        out = subprocess.run(["git", *args], capture_output=True, text=True, timeout=10)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _git_repo() -> str | None:
    url = _git("remote", "get-url", "origin")
    if not url:
        return None
    url = url.removesuffix(".git")
    if url.startswith("git@"):  # git@github.com:owner/name
        return url.split(":", 1)[-1]
    parts = url.split("/")  # https://github.com/owner/name
    return "/".join(parts[-2:]) if len(parts) >= 2 else None


def _git_branch() -> str:
    return _git("rev-parse", "--abbrev-ref", "HEAD") or "main"


if __name__ == "__main__":
    raise SystemExit(main())
