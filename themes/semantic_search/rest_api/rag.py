"""RAG answer generation over retrieved blog passages.

The retriever returns the top-k hits (snippet only); here we fetch their full
``body`` via a single ``mget``, build a numbered context, and ask an
OpenAI-compatible LLM to answer with ``[n]`` citations.

The LLM is configured by env vars so the same code targets an external API
(OpenAI/Azure/…) **or** a local Ollama instance (``/v1`` compatible):
``LLM_BASE_URL``, ``LLM_API_KEY``, ``LLM_MODEL``, ``LLM_TIMEOUT``.
"""
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "")
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "60"))

BODY_TRUNCATE_CHARS = 2000

_client = None


class LlmNotConfigured(RuntimeError):
    """LLM env vars missing, SDK absent, or the LLM endpoint is unreachable."""


def _get_llm_client():
    """Instantiate the OpenAI-compatible client once (lazily)."""
    global _client
    if _client is not None:
        return _client
    if not LLM_BASE_URL or not LLM_MODEL:
        raise LlmNotConfigured(
            "LLM not configured: set LLM_BASE_URL and LLM_MODEL "
            "(and LLM_API_KEY for an external API)."
        )
    try:
        from openai import OpenAI
    except ImportError as exc:  # pragma: no cover - dep declared in requirements
        raise LlmNotConfigured(f"openai SDK not installed: {exc}") from exc
    _client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY or "not-needed")
    return _client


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
) -> Tuple[str, Dict[str, str]]:
    """Ask the LLM to answer ``query`` from ``passages``; return ``(answer, prompts)``."""
    client = _get_llm_client()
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
            model=LLM_MODEL,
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
    return answer, {"system_prompt": system, "user_prompt": user}
