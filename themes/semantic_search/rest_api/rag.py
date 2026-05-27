"""RAG answer generation over retrieved blog passages.

The retriever returns the top-k hits (snippet only); here we fetch their full
``body`` via a single ``mget``, build a numbered context, and ask an
OpenAI-compatible LLM to answer with ``[n]`` citations.

The LLM is configured by env vars so the same code targets an external API
(OpenAI/Azure/…) **or** a local Ollama instance (``/v1`` compatible):
``LLM_BASE_URL``, ``LLM_API_KEY``, ``LLM_MODEL``, ``LLM_TIMEOUT``.
"""
import json
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "")
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "60"))

BODY_TRUNCATE_CHARS = 2000

# Remote-model catalog (no secrets — references env var *names*, not keys).
_CATALOG_PATH = os.environ.get(
    "MODELS_CATALOG_PATH",
    os.path.join(os.path.dirname(__file__), "models_catalog.json"),
)

# One OpenAI-compatible client per base_url (Ollama + each remote endpoint).
_clients: Dict[str, Any] = {}
_remote_catalog: Optional[List[Dict[str, Any]]] = None


class LlmNotConfigured(RuntimeError):
    """LLM env vars missing, SDK absent, or the LLM endpoint is unreachable."""


def _client_for(base_url: str, api_key: str):
    """Return a cached OpenAI-compatible client for ``base_url`` (lazily built)."""
    client = _clients.get(base_url)
    if client is not None:
        return client
    try:
        from openai import OpenAI
    except ImportError as exc:  # pragma: no cover - dep declared in requirements
        raise LlmNotConfigured(f"openai SDK not installed: {exc}") from exc
    client = OpenAI(base_url=base_url, api_key=api_key or "not-needed")
    _clients[base_url] = client
    return client


def load_remote_catalog() -> List[Dict[str, Any]]:
    """Load the remote-model catalog (cached); unreadable → [] + warning."""
    global _remote_catalog
    if _remote_catalog is not None:
        return _remote_catalog
    try:
        with open(_CATALOG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        _remote_catalog = data.get("remote_models", []) or []
    except (OSError, ValueError) as exc:
        logger.warning("remote model catalog unreadable (%s); none loaded", exc)
        _remote_catalog = []
    return _remote_catalog


def _ollama_root() -> str:
    """Ollama base URL = ``LLM_BASE_URL`` without the OpenAI ``/v1`` suffix."""
    base = LLM_BASE_URL.rstrip("/")
    if base.endswith("/v1"):
        base = base[: -len("/v1")].rstrip("/")
    return base


def discover_ollama_models() -> List[Dict[str, Any]]:
    """List local Ollama models via ``GET /api/tags``; any error → []."""
    root = _ollama_root()
    if not root:
        return []
    try:
        resp = httpx.get(f"{root}/api/tags", timeout=5.0)
        resp.raise_for_status()
        models = resp.json().get("models", [])
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Ollama model discovery failed (%s); none listed", exc)
        return []
    out = []
    for m in models:
        name = m.get("name") or m.get("model")
        if name:
            out.append({"id": f"ollama:{name}", "label": name,
                        "provider": "ollama", "available": True})
    return out


def list_models() -> List[Dict[str, Any]]:
    """Selectable models for the UI: discovered Ollama ∪ catalog (no secrets).

    Each entry carries ``available`` — Ollama: pulled; remote: API-key env set.
    """
    models = discover_ollama_models()
    for entry in load_remote_catalog():
        models.append({
            "id": entry["id"],
            "label": entry.get("label", entry["id"]),
            "provider": entry.get("provider", "remote"),
            "available": bool(os.environ.get(entry.get("api_key_env", ""))),
        })
    return models


def resolve_model(model_id: Optional[str]) -> Tuple[str, str, str]:
    """Resolve a model id → ``(base_url, api_key, model)`` (no discovery).

    Empty/None → env default (``LLM_*``). ``ollama:<name>`` → local Ollama via
    ``LLM_BASE_URL``. A remote id → catalog entry + key read from the
    environment at call time. Any missing requirement raises ``LlmNotConfigured``.
    """
    if not model_id:
        if not LLM_BASE_URL or not LLM_MODEL:
            raise LlmNotConfigured(
                "LLM not configured: set LLM_BASE_URL and LLM_MODEL "
                "(and LLM_API_KEY for an external API)."
            )
        return LLM_BASE_URL, LLM_API_KEY, LLM_MODEL

    if model_id.startswith("ollama:"):
        if not LLM_BASE_URL:
            raise LlmNotConfigured(
                "Ollama not configured: set LLM_BASE_URL to the Ollama /v1 endpoint."
            )
        return LLM_BASE_URL, LLM_API_KEY or "ollama", model_id[len("ollama:"):]

    for entry in load_remote_catalog():
        if entry.get("id") == model_id:
            api_key_env = entry.get("api_key_env", "")
            key = os.environ.get(api_key_env, "")
            if not key:
                raise LlmNotConfigured(
                    f"Missing API key: set {api_key_env} to use "
                    f"{entry.get('label', model_id)}."
                )
            return entry["base_url"], key, entry["model"]

    raise LlmNotConfigured(f"Unknown model id: {model_id}")


def fetch_passages(es, index: str, hits: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """One ``mget`` over the hit ids → ``(passages, citations)``.

    ``passages`` carries the full ``body`` for the LLM context; ``citations``
    keeps the retrieval-side metadata (score, snippet) for the response.
    """
    ids = [h["id"] for h in hits]
    sources: Dict[str, Dict[str, Any]] = {}
    if ids:
        docs = [{"_id": _id, "_source": ["title", "url", "body"]} for _id in ids]
        resp = es.mget(index=index, body={"docs": docs})
        for doc in resp["docs"]:
            if doc.get("found"):
                sources[doc["_id"]] = doc.get("_source", {})

    passages, citations = [], []
    for n, h in enumerate(hits, start=1):
        src = sources.get(h["id"], {})
        passages.append({
            "title": src.get("title") or h.get("title"),
            "url": src.get("url") or h.get("url"),
            "body": src.get("body") or h.get("snippet") or "",
        })
        citations.append({
            "n": n,
            "id": h["id"],
            "title": h.get("title"),
            "url": h.get("url"),
            "score": h.get("score", 0.0),
            "snippet": h.get("snippet"),
        })
    return passages, citations


def build_context(passages: List[Dict[str, Any]]) -> str:
    """Number the passages ``[1..k]`` with title + URL + truncated body."""
    blocks = []
    for n, p in enumerate(passages, start=1):
        title = p.get("title") or "(untitled)"
        url = p.get("url") or ""
        body = (p.get("body") or "")[:BODY_TRUNCATE_CHARS]
        blocks.append(f"[{n}] {title}\nURL: {url}\n{body}")
    return "\n\n".join(blocks)


_PROMPT_PATH = os.path.join(os.path.dirname(__file__), "prompts", "rag_system_prompt.txt")
_FALLBACK_SYSTEM_PROMPT = (
    "You are a documentation search assistant. Answer the question using "
    "ONLY the numbered CONTEXT passages below. Cite every statement with the "
    "matching passage marker, e.g. [1] or [2]. If the answer is not in the "
    "context, say so explicitly instead of guessing. "
    "Write your whole answer in {lang_name}."
)


def default_system_prompt() -> str:
    """Raw default system prompt template (keeps the {lang_name} token)."""
    try:
        with open(_PROMPT_PATH, encoding="utf-8") as f:
            text = f.read().strip()
            return text or _FALLBACK_SYSTEM_PROMPT
    except OSError as exc:
        logger.warning("RAG prompt file unreadable (%s); using built-in default", exc)
        return _FALLBACK_SYSTEM_PROMPT


def generate_answer(
    query: str,
    lang: str,
    passages: List[Dict[str, Any]],
    instruction: Optional[str] = None,
    system_prompt: Optional[str] = None,
    model_id: Optional[str] = None,
) -> Tuple[str, str, Dict[str, str]]:
    """Ask the LLM to answer ``query`` from ``passages``.

    ``model_id`` selects the target model (empty/None → env default); returns
    ``(answer, model, prompts)`` where ``model`` is the resolved model name.
    """
    base_url, api_key, model = resolve_model(model_id)
    client = _client_for(base_url, api_key)
    lang_name = "français" if lang == "fr" else "English"
    template = (system_prompt or "").strip() or default_system_prompt()
    system = template.replace("{lang_name}", lang_name)
    parts = [f"Question: {query}"]
    if instruction and instruction.strip():
        parts.append(f"Instruction: {instruction.strip()}")
    parts.append(f"CONTEXT:\n{build_context(passages)}")
    user = "\n\n".join(parts)
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            timeout=LLM_TIMEOUT,
        )
    except Exception as exc:  # noqa: BLE001 - any LLM/network error → clean 503
        logger.warning("LLM request failed: %s", exc)
        raise LlmNotConfigured(f"LLM request failed: {exc}") from exc
    answer = resp.choices[0].message.content or ""
    return answer, model, {"system_prompt": system, "user_prompt": user}
