"""RAG answer generation over retrieved blog passages.

The retriever returns the top-k hits (snippet only); here we fetch their full
``body`` via a single ``mget``, build a numbered context, and ask an
OpenAI-compatible LLM to answer with ``[n]`` citations.

The LLM is configured by env vars so the same code targets an external API
(OpenAI/Azure/…) **or** a local Ollama instance (``/v1`` compatible):
``LLM_BASE_URL``, ``LLM_API_KEY``, ``LLM_MODEL``, ``LLM_TIMEOUT``.
"""
import fnmatch
import logging
import math
import os
from typing import Any, Dict, List, Optional, Tuple

import httpx

from rag_config import get_rag_config

logger = logging.getLogger(__name__)

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "")
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "60"))
OLLAMA_SERVERS = os.environ.get("OLLAMA_SERVERS", "")
VLLM_SERVERS = os.environ.get("VLLM_SERVERS", "")
LLAMACPP_SERVERS = os.environ.get("LLAMACPP_SERVERS", "")

# Display names for remote providers surfaced as "servers" in the UI.
_PROVIDER_LABELS = {"openai": "OpenAI", "gemini": "Gemini", "anthropic": "Anthropic"}

BODY_TRUNCATE_CHARS = int(os.environ.get("BODY_TRUNCATE_CHARS", "2000"))
# num_ctx sizing (Ollama only). num_ctx is a TOKEN budget for prompt + answer;
# Ollama has no pre-inference tokenizer, so we estimate tokens from the assembled
# prompt's char length (~3.5 chars/token, FR/EN) and reserve room for the answer.
CHARS_PER_TOKEN = 3.5
CONTEXT_MARGIN_TOKENS = 1024

# One OpenAI-compatible client per base_url (Ollama + each remote endpoint).
_clients: Dict[str, Any] = {}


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
    """Remote-model catalog as dicts (from the RAG config; unreadable → [])."""
    return [m.model_dump() for m in get_rag_config().remote_models]


def _ollama_root() -> str:
    """Ollama base URL = ``LLM_BASE_URL`` without the OpenAI ``/v1`` suffix."""
    base = LLM_BASE_URL.rstrip("/")
    if base.endswith("/v1"):
        base = base[: -len("/v1")].rstrip("/")
    return base


def _v1(root: str) -> str:
    """OpenAI-compatible endpoint for an Ollama root URL."""
    return root.rstrip("/") + "/v1"


def _tags(root: str) -> str:
    """Ollama model-listing endpoint for an Ollama root URL."""
    return root.rstrip("/") + "/api/tags"


def _models_url(root: str) -> str:
    """OpenAI model-listing endpoint (vLLM) for a root URL."""
    return root.rstrip("/") + "/v1/models"


def ollama_servers() -> List[Dict[str, str]]:
    """Configured Ollama servers from ``OLLAMA_SERVERS`` (``name=url,name2=url2``).

    URLs are root URLs (no ``/v1``). Empty/unset → a single ``default`` server
    derived from ``LLM_BASE_URL`` (backward compatible).
    """
    out: List[Dict[str, str]] = []
    for chunk in OLLAMA_SERVERS.split(","):
        chunk = chunk.strip()
        if not chunk or "=" not in chunk:
            continue
        name, _, url = chunk.partition("=")
        name, url = name.strip(), url.strip().rstrip("/")
        if name and url:
            out.append({"id": name, "label": name, "root": url})
    if not out:
        out.append({"id": "default", "label": "Défaut (env)", "root": _ollama_root()})
    return out


def discover_ollama_models(root: str) -> List[Dict[str, Any]]:
    """List a server's Ollama models via ``GET <root>/api/tags``; any error → []."""
    if not root:
        return []
    try:
        resp = httpx.get(_tags(root), timeout=5.0)
        resp.raise_for_status()
        models = resp.json().get("models", [])
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Ollama model discovery failed at %s (%s); none listed", root, exc)
        return []
    out = []
    for m in models:
        name = m.get("name") or m.get("model")
        if name:
            out.append({"id": f"ollama:{name}", "label": name,
                        "provider": "ollama", "available": True})
    return out


def _parse_servers(env_str: str) -> List[Dict[str, str]]:
    """Parse a ``name=url,name2=url2`` server list into ``{id,label,root}`` dicts.

    URLs are root URLs (no ``/v1``), like Ollama. Empty/unset → ``[]`` (no
    env-default fallback): such a server only appears when explicitly listed.
    Shared by ``vllm_servers`` and ``llamacpp_servers`` (identical parsing).
    """
    out: List[Dict[str, str]] = []
    for chunk in env_str.split(","):
        chunk = chunk.strip()
        if not chunk or "=" not in chunk:
            continue
        name, _, url = chunk.partition("=")
        name, url = name.strip(), url.strip().rstrip("/")
        if name and url:
            out.append({"id": name, "label": name, "root": url})
    return out


def vllm_servers() -> List[Dict[str, str]]:
    """Configured vLLM servers from ``VLLM_SERVERS`` (``name=url,name2=url2``)."""
    return _parse_servers(VLLM_SERVERS)


def llamacpp_servers() -> List[Dict[str, str]]:
    """Configured llama.cpp servers from ``LLAMACPP_SERVERS`` (``name=url,…``)."""
    return _parse_servers(LLAMACPP_SERVERS)


def discover_openai_models(root: str, provider: str) -> List[Dict[str, Any]]:
    """List an OpenAI-compatible server's models via ``GET <root>/v1/models``.

    Shared by vLLM and llama.cpp (byte-identical ``{"data":[{"id":…}]}`` shape);
    ids are namespaced ``f"{provider}:{name}"``. Any error → ``[]``.
    """
    if not root:
        return []
    try:
        resp = httpx.get(_models_url(root), timeout=5.0)
        resp.raise_for_status()
        models = resp.json().get("data", [])
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("%s model discovery failed at %s (%s); none listed", provider, root, exc)
        return []
    out = []
    for m in models:
        name = m.get("id")
        if name:
            out.append({"id": f"{provider}:{name}", "label": name,
                        "provider": provider, "available": True})
    return out


def discover_vllm_models(root: str) -> List[Dict[str, Any]]:
    """List a server's vLLM models via ``GET <root>/v1/models``; any error → []."""
    return discover_openai_models(root, "vllm")


def discover_llamacpp_models(root: str) -> List[Dict[str, Any]]:
    """List a server's llama.cpp models via ``GET <root>/v1/models``; any error → []."""
    return discover_openai_models(root, "llamacpp")


def remote_providers() -> List[Dict[str, Any]]:
    """Distinct remote providers from the catalog; ``available`` if a key env is set."""
    avail: Dict[str, bool] = {}
    for entry in load_remote_catalog():
        provider = entry.get("provider", "remote")
        has_key = bool(os.environ.get(entry.get("api_key_env", "")))
        avail[provider] = avail.get(provider, False) or has_key
    return [{"id": p, "label": _PROVIDER_LABELS.get(p, p), "available": a}
            for p, a in avail.items()]


def list_servers() -> Dict[str, Any]:
    """LLM servers for the UI: Ollama ∪ vLLM servers ∪ remote providers + default id."""
    servers = [{"id": s["id"], "label": s["label"], "kind": "ollama", "available": True}
               for s in ollama_servers()]
    default = servers[0]["id"] if servers else ""
    for s in vllm_servers():
        servers.append({"id": s["id"], "label": s["label"],
                        "kind": "vllm", "available": True})
    for s in llamacpp_servers():
        servers.append({"id": s["id"], "label": s["label"],
                        "kind": "llamacpp", "available": True})
    for p in remote_providers():
        servers.append({"id": p["id"], "label": p["label"],
                        "kind": "remote", "available": p["available"]})
    return {"servers": servers, "default": default}


def _remote_models_for(provider: str) -> List[Dict[str, Any]]:
    """Catalog entries for a remote ``provider`` (``available`` reflects its key)."""
    out = []
    for entry in load_remote_catalog():
        if entry.get("provider") == provider:
            out.append({
                "id": entry["id"],
                "label": entry.get("label", entry["id"]),
                "provider": entry.get("provider", "remote"),
                "available": bool(os.environ.get(entry.get("api_key_env", ""))),
            })
    return out


def models_for_server(server_id: Optional[str], kind: Optional[str] = None) -> List[Dict[str, Any]]:
    """Selectable models for one server (no secrets).

    Identity is ``(kind, id)``: a server id is only unique *within* its kind, so
    when ``kind`` is provided we dispatch on it — a shared id (e.g. the same
    label across Ollama/vLLM/llama.cpp) can no longer shadow another backend.
    Without ``kind`` we fall back to id-only probing (backward-compatible direct
    API use). Empty id → default Ollama server.
    """
    local = {
        "ollama": (ollama_servers, discover_ollama_models),
        "vllm": (vllm_servers, discover_vllm_models),
        "llamacpp": (llamacpp_servers, discover_llamacpp_models),
    }
    if kind in local:
        servers_fn, discover = local[kind]
        servers = {s["id"]: s for s in servers_fn()}
        if not server_id:
            server_id = next(iter(servers), "")
        if server_id in servers:
            return discover(servers[server_id]["root"])
        return []
    if kind == "remote":
        return _remote_models_for(server_id or "")

    servers = {s["id"]: s for s in ollama_servers()}
    vservers = {s["id"]: s for s in vllm_servers()}
    lservers = {s["id"]: s for s in llamacpp_servers()}
    if not server_id:
        server_id = next(iter(servers), "")
    if server_id in servers:
        return discover_ollama_models(servers[server_id]["root"])
    if server_id in vservers:
        return discover_vllm_models(vservers[server_id]["root"])
    if server_id in lservers:
        return discover_llamacpp_models(lservers[server_id]["root"])
    return _remote_models_for(server_id or "")


def resolve_model(model_id: Optional[str], server_id: Optional[str] = None) -> Tuple[str, str, str]:
    """Resolve a model id → ``(base_url, api_key, model)`` (no discovery).

    Empty/None → env default (``LLM_*``). ``ollama:<name>`` → the Ollama server
    named by ``server_id`` (else ``LLM_BASE_URL``). ``vllm:<name>`` → the vLLM
    server named by ``server_id`` (no key). A remote id → catalog entry + key
    read from the environment at call time. Missing requirement → ``LlmNotConfigured``.
    """
    if not model_id:
        if not LLM_BASE_URL or not LLM_MODEL:
            raise LlmNotConfigured(
                "LLM not configured: set LLM_BASE_URL and LLM_MODEL "
                "(and LLM_API_KEY for an external API)."
            )
        return LLM_BASE_URL, LLM_API_KEY, LLM_MODEL

    if model_id.startswith("ollama:"):
        servers = {s["id"]: s for s in ollama_servers()}
        root = servers[server_id]["root"] if server_id in servers else _ollama_root()
        if not root:
            raise LlmNotConfigured(
                "Ollama not configured: set LLM_BASE_URL or OLLAMA_SERVERS."
            )
        return _v1(root), LLM_API_KEY or "ollama", model_id[len("ollama:"):]

    if model_id.startswith("vllm:"):
        servers = {s["id"]: s for s in vllm_servers()}
        if server_id not in servers:
            raise LlmNotConfigured(
                "vLLM not configured: set VLLM_SERVERS."
            )
        root = servers[server_id]["root"]
        return _v1(root), "not-needed", model_id[len("vllm:"):]

    if model_id.startswith("llamacpp:"):
        servers = {s["id"]: s for s in llamacpp_servers()}
        if server_id not in servers:
            raise LlmNotConfigured(
                "llama.cpp not configured: set LLAMACPP_SERVERS."
            )
        root = servers[server_id]["root"]
        return _v1(root), "not-needed", model_id[len("llamacpp:"):]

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


def _truncate_on_word_boundary(text: str, limit: int) -> str:
    """Cut ``text`` to at most ``limit`` chars at the last whitespace boundary
    (space/newline) before the limit, so we never split a word. Fall back to a
    hard cut when no boundary exists within the window."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    boundary = max(cut.rfind(" "), cut.rfind("\n"))
    return cut[:boundary] if boundary > 0 else cut


def _is_ollama_target(base_url: str, model_id: Optional[str]) -> bool:
    if (model_id or "").startswith("ollama:"):
        return True
    target = base_url.rstrip("/")
    return any(_v1(s["root"]).rstrip("/") == target for s in ollama_servers())


def build_context(passages: List[Dict[str, Any]]) -> str:
    """Number the passages ``[1..k]`` with title + URL + truncated body."""
    blocks = []
    for n, p in enumerate(passages, start=1):
        title = p.get("title") or "(untitled)"
        url = p.get("url") or ""
        body = _truncate_on_word_boundary(p.get("body") or "", BODY_TRUNCATE_CHARS)
        blocks.append(f"[{n}] {title}\nURL: {url}\n{body}")
    return "\n\n".join(blocks)


def default_system_prompt() -> str:
    """Raw default system prompt template (keeps the {lang_name} token)."""
    return get_rag_config().system_prompt.strip()


def _merge_system_into_user(model: str) -> bool:
    """Whether ``model`` needs the system prompt folded into the user turn rather
    than a separate ``role: system`` message. Driven by the ``model_profiles`` glob
    patterns in the RAG config (first match wins); e.g. Gemma's chat template has
    no system role, so a separate system message is rejected/mishandled."""
    name = (model or "").lower()
    for mp in get_rag_config().model_profiles:
        if fnmatch.fnmatch(name, mp.pattern.lower()):
            return mp.merge_system
    return False


def _rearticulate_guard(model: str) -> bool:
    """Whether to append a short anti-hallucination reminder at the end of the user
    turn for ``model``. Driven by the same ``model_profiles`` globs (first match
    wins); set for system-folded models where the top-of-prompt rule loses
    salience over a long context (lost-in-the-middle)."""
    name = (model or "").lower()
    for mp in get_rag_config().model_profiles:
        if fnmatch.fnmatch(name, mp.pattern.lower()):
            return mp.rearticulate_guard
    return False


def _send_sampling_params(model: str) -> bool:
    """Whether to send sampling params (``temperature``) to ``model``. Driven by
    the same ``model_profiles`` globs (first match wins; default ``True``). Set
    ``false`` for models that reject them — recent Anthropic models (Opus 4.7/4.8,
    Sonnet 5, Fable 5) return HTTP 400 when ``temperature`` is present."""
    name = (model or "").lower()
    for mp in get_rag_config().model_profiles:
        if fnmatch.fnmatch(name, mp.pattern.lower()):
            return mp.send_sampling_params
    return True


# Short reminder re-stated at the END of the user turn for system-folded models.
GUARD_REMINDER = (
    "Rappel : réponds UNIQUEMENT à partir des passages numérotés ci-dessus, "
    "cite-les entre crochets (ex. [1]), et si l'information manque dis-le "
    "explicitement sans rien inventer."
)


def generate_answer(
    query: str,
    lang: str,
    passages: List[Dict[str, Any]],
    instruction: Optional[str] = None,
    system_prompt: Optional[str] = None,
    model_id: Optional[str] = None,
    server_id: Optional[str] = None,
) -> Tuple[str, str, Dict[str, Any]]:
    """Ask the LLM to answer ``query`` from ``passages``.

    ``model_id`` selects the target model (empty/None → env default) and
    ``server_id`` the Ollama host for ``ollama:*`` ids; returns
    ``(answer, model, prompts)`` where ``model`` is the resolved model name
    and ``prompts`` also carries the final ``messages`` list sent to the LLM.
    """
    base_url, api_key, model = resolve_model(model_id, server_id)
    client = _client_for(base_url, api_key)
    lang_name = "français" if lang == "fr" else "English"
    template = (system_prompt or "").strip() or default_system_prompt()
    system = template.replace("{lang_name}", lang_name)
    parts = [f"Question: {query}"]
    if instruction and instruction.strip():
        parts.append(f"Instruction: {instruction.strip()}")
    parts.append(f"CONTEXT:\n{build_context(passages)}")
    user = "\n\n".join(parts)
    if _rearticulate_guard(model):
        # System-folded model: re-state the key rule near the generation zone.
        user = f"{user}\n\n{GUARD_REMINDER}"
    kwargs: Dict[str, Any] = {}
    if _send_sampling_params(model):
        kwargs["temperature"] = 0
    if _is_ollama_target(base_url, model_id):
        prompt_tokens = math.ceil((len(system) + len(user)) / CHARS_PER_TOKEN)
        kwargs["extra_body"] = {"options": {"num_ctx": prompt_tokens + CONTEXT_MARGIN_TOKENS}}
    if _merge_system_into_user(model):
        # No separate system role (e.g. Gemma): fold it into the user turn.
        messages = [{"role": "user", "content": f"{system}\n\n{user}"}]
    else:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            timeout=LLM_TIMEOUT,
            **kwargs,
        )
    except Exception as exc:  # noqa: BLE001 - any LLM/network error → clean 503
        logger.warning("LLM request failed: %s", exc)
        raise LlmNotConfigured(f"LLM request failed: {exc}") from exc
    answer = resp.choices[0].message.content or ""
    return answer, model, {"system_prompt": system, "user_prompt": user,
                           "base_url": base_url, "messages": messages}
