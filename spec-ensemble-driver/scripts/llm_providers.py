"""Dependency-free provider layer for the spec-ensemble-driver skill.

Three providers (OpenAI, Gemini, OpenRouter) behind one `call(provider, ...)`
function. Uses only the stdlib (urllib + json) so the skill needs no pip install
and degrades to a clear error if a key is missing.

Mocking: pass `mock_dir` (or set WEQS_MOCK_DIR) and the call reads a fixture file
instead of hitting the network. This is what lets the evals exercise the full
orchestration/parsing path for free. Live calls happen only when no mock_dir is set.

Fixture filename convention inside mock_dir:
    proposal_<provider>.txt     # raw text a provider would return for a proposal
    judge_<provider>.json       # raw JSON a judge model would return
The `kind` argument ("proposal" | "judge") + provider name pick the file.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request


def load_dotenv():
    """Populate os.environ from a .env file so keys never need to live in the
    shell profile. Real environment variables win over .env (standard
    precedence), so an explicit export still overrides the file.

    Search order: $WEQS_ENV_FILE, then the skill root (.env next to this
    package), then ./.env in the current working directory. Returns the path
    loaded, or None.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.environ.get("WEQS_ENV_FILE"),
        os.path.join(here, "..", ".env"),   # skill root: spec-ensemble-driver/.env
        os.path.join(os.getcwd(), ".env"),
    ]
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key, val = key.strip(), val.strip().strip('"').strip("'")
                os.environ.setdefault(key, val)  # real env wins
        return path
    return None


# Load .env at import so every script using this module benefits.
load_dotenv()

# Default models. Different families on purpose so the ensemble has real
# diversity rather than three near-identical answers. Every one is overridable
# via env var (below) or a CLI flag that the caller threads in.
DEFAULT_MODELS = {
    "openai": os.environ.get("OPENAI_MODEL", "gpt-5.1"),
    "gemini": os.environ.get("GEMINI_MODEL", "gemini-3-pro"),
    "openrouter": os.environ.get("OPENROUTER_MODEL", "anthropic/claude-opus-4.1"),
}

KEY_ENV = {
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}

PROVIDERS = tuple(KEY_ENV.keys())


class ProviderError(RuntimeError):
    """A provider call failed in a way the caller should surface, not swallow."""


def require_keys(providers, mock_dir=None):
    """Fail loudly and early if a required key is missing. No-op in mock mode."""
    if mock_dir:
        return
    missing = [KEY_ENV[p] for p in providers if not os.environ.get(KEY_ENV[p])]
    if missing:
        raise ProviderError(
            "Missing required API key(s): "
            + ", ".join(missing)
            + ".\nExport them, or pass --mock-dir to run offline against fixtures."
        )


def _http_post(url, headers, payload, timeout):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _read_fixture(mock_dir, kind, provider):
    # judge + rerank verdicts are JSON; proposals and revisions are plain text.
    ext = "json" if kind in ("judge", "rerank") else "txt"
    path = os.path.join(mock_dir, f"{kind}_{provider}.{ext}")
    if not os.path.exists(path):
        raise ProviderError(f"Mock fixture not found: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def call(provider, prompt, *, model=None, kind="proposal", mock_dir=None,
         timeout=120, max_tokens=16000):
    """Return raw text from `provider` for `prompt`.

    `kind` only matters for mock-file selection. Returns a dict:
        {provider, model, text, latency_ms, error}
    `error` is None on success; on failure `text` is "" and `error` is the message
    so a single dead provider degrades the ensemble instead of killing the run.
    """
    model = model or DEFAULT_MODELS[provider]
    mock_dir = mock_dir or os.environ.get("WEQS_MOCK_DIR")
    started = time.time()

    try:
        if mock_dir:
            text = _read_fixture(mock_dir, kind, provider)
        else:
            text = _live_call(provider, prompt, model, timeout, max_tokens)
        return {
            "provider": provider, "model": model, "text": text,
            "latency_ms": int((time.time() - started) * 1000), "error": None,
        }
    except (urllib.error.URLError, urllib.error.HTTPError, ProviderError,
            KeyError, ValueError, TimeoutError) as exc:
        return {
            "provider": provider, "model": model, "text": "",
            "latency_ms": int((time.time() - started) * 1000), "error": str(exc),
        }


def _live_call(provider, prompt, model, timeout, max_tokens):
    key = os.environ.get(KEY_ENV[provider])
    if not key:
        raise ProviderError(f"{KEY_ENV[provider]} not set")

    if provider in ("openai", "openrouter"):
        # OPENAI_BASE_URL lets the openai slot be pointed at an OpenAI-compatible
        # endpoint (e.g. OpenRouter) so the ensemble can run two OpenRouter-served
        # models under distinct provider identities. Defaults preserve old behaviour.
        base = ("https://openrouter.ai/api/v1/chat/completions"
                if provider == "openrouter"
                else os.environ.get("OPENAI_BASE_URL",
                                    "https://api.openai.com/v1/chat/completions"))
        headers = {"Authorization": f"Bearer {key}",
                   "Content-Type": "application/json"}
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_completion_tokens": max_tokens,
        }
        body = _http_post(base, headers, payload, timeout)
        return body["choices"][0]["message"]["content"]

    if provider == "gemini":
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent?key={key}")
        headers = {"Content-Type": "application/json"}
        payload = {"contents": [{"parts": [{"text": prompt}]}],
                   "generationConfig": {"maxOutputTokens": max_tokens}}
        body = _http_post(url, headers, payload, timeout)
        parts = body["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)

    raise ProviderError(f"Unknown provider: {provider}")
