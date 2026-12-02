"""Flask blueprint for the blog search comparison UI.

The browser talks to Flask (port 5001) which proxies the JSON payload to the
FastAPI backend (port 8001) — avoids exposing the backend cross-origin and
keeps a single auth surface inside the container network.
"""
import os
import tempfile
import threading
from pathlib import Path

import httpx
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, url_for


SEARCH_API_URL = os.environ.get("SEARCH_API_URL", "http://search_api:8001")
PROXY_TIMEOUT_SECONDS = 60.0
RAG_PROXY_TIMEOUT_SECONDS = 120.0
DEFAULT_PROMPT_TIMEOUT_SECONDS = 5.0
# Saved queries, one per line in order of addition (shared by / and /elasticsearch).
SEARCH_HISTORY_FILE = Path(os.environ.get(
    "SEARCH_HISTORY_FILE",
    Path(__file__).resolve().parents[3] / "data" / "search-history.txt"))
_history_lock = threading.Lock()


search_bp = Blueprint(
    "search",
    __name__,
    template_folder="templates",
)


def _fetch_default_system_prompt() -> str:
    """Fetch the default RAG system prompt from the API (server-side, at render)."""
    try:
        r = httpx.get(f"{SEARCH_API_URL}/api/rag/default-prompt",
                      timeout=DEFAULT_PROMPT_TIMEOUT_SECONDS)
        r.raise_for_status()
        return r.json().get("system_prompt", "")
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
        current_app.logger.warning("default prompt fetch failed: %s", exc)
        return ""


def _fetch_servers() -> dict:
    """Fetch the selectable LLM servers from the API (server-side, at render)."""
    try:
        r = httpx.get(f"{SEARCH_API_URL}/api/rag/servers",
                      timeout=DEFAULT_PROMPT_TIMEOUT_SECONDS)
        r.raise_for_status()
        data = r.json()
        return {"servers": data.get("servers", []), "default": data.get("default", "")}
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
        current_app.logger.warning("servers fetch failed: %s", exc)
        return {"servers": [], "default": ""}


def _fetch_models(server: str = None, kind: str = None) -> dict:
    """Fetch the selectable RAG models for ``(kind, server)`` from the API (at render)."""
    params = {}
    if server:
        params["server"] = server
    if kind:
        params["kind"] = kind
    try:
        r = httpx.get(f"{SEARCH_API_URL}/api/rag/models",
                      params=params or None,
                      timeout=DEFAULT_PROMPT_TIMEOUT_SECONDS)
        r.raise_for_status()
        data = r.json()
        return {"default": data.get("default", ""), "models": data.get("models", [])}
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
        current_app.logger.warning("models fetch failed: %s", exc)
        return {"default": "", "models": []}


def _rag_context():
    """Template context of the shared RAG options block (index.html, compare.html)."""
    servers = _fetch_servers()
    default_kind = next((s["kind"] for s in servers["servers"]
                         if s["id"] == servers["default"]), None)
    models = _fetch_models(servers["default"], default_kind)
    return dict(default_system_prompt=_fetch_default_system_prompt(),
                rag_servers=servers["servers"],
                rag_default_server=servers["default"],
                rag_models=models["models"],
                rag_default_model=models["default"])


@search_bp.route("/")
def compare():
    """Multi-engine comparison page (ES / OpenSearch / Solr, search_proxy adapters)."""
    return render_template("compare.html", **_rag_context())


@search_bp.route("/compare")
def compare_legacy():
    """Former URL of the comparison page, kept for existing links."""
    return redirect(url_for("search.compare"))


@search_bp.route("/elasticsearch")
def index():
    return render_template("index.html", api_base=SEARCH_API_URL, **_rag_context())


# /api/proxy/* endpoints of the search API (multi-engine comparison) → method, timeout.
_PROXY_ENDPOINTS = {
    "engines": ("GET", PROXY_TIMEOUT_SECONDS),
    "indices": ("GET", PROXY_TIMEOUT_SECONDS),
    "facets": ("GET", PROXY_TIMEOUT_SECONDS),
    "search": ("POST", PROXY_TIMEOUT_SECONDS),
    "rag": ("POST", RAG_PROXY_TIMEOUT_SECONDS),
}


@search_bp.route("/api/proxy/<name>-proxy", methods=["GET", "POST"])
def engine_proxy(name):
    """Forward to the FastAPI /api/proxy/<name> endpoint (query string or JSON body)."""
    if name not in _PROXY_ENDPOINTS:
        return jsonify({"success": False, "message": f"unknown endpoint: {name}"}), 404
    method, timeout = _PROXY_ENDPOINTS[name]
    try:
        resp = httpx.request(
            method,
            f"{SEARCH_API_URL}/api/proxy/{name}",
            params=request.args or None,
            json=(request.get_json(silent=True) or {}) if method == "POST" else None,
            timeout=timeout,
        )
    except httpx.RequestError as exc:
        return jsonify({"success": False, "message": f"search-api unreachable: {exc}"}), 502
    return (resp.text, resp.status_code, {"Content-Type": resp.headers.get("Content-Type", "application/json")})


@search_bp.route("/api/search-proxy", methods=["POST"])
def search_proxy():
    """Forward the JSON body to the FastAPI search endpoint."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = httpx.post(
            f"{SEARCH_API_URL}/api/search",
            json=payload,
            timeout=PROXY_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        return jsonify({"success": False, "message": f"search-api unreachable: {exc}"}), 502
    return (resp.text, resp.status_code, {"Content-Type": resp.headers.get("Content-Type", "application/json")})


@search_bp.route("/api/mark-semantic-proxy", methods=["POST"])
def mark_semantic_proxy():
    """Forward the JSON body to the FastAPI lexical-marking endpoint."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = httpx.post(
            f"{SEARCH_API_URL}/api/mark-semantic",
            json=payload,
            timeout=PROXY_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        return jsonify({"success": False, "message": f"search-api unreachable: {exc}"}), 502
    return (resp.text, resp.status_code, {"Content-Type": resp.headers.get("Content-Type", "application/json")})


@search_bp.route("/api/rag-models-proxy", methods=["GET"])
def rag_models_proxy():
    """Forward the model listing for a server to the FastAPI RAG models endpoint."""
    server = request.args.get("server")
    kind = request.args.get("kind")
    params = {}
    if server:
        params["server"] = server
    if kind:
        params["kind"] = kind
    try:
        resp = httpx.get(
            f"{SEARCH_API_URL}/api/rag/models",
            params=params or None,
            timeout=PROXY_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        return jsonify({"success": False, "message": f"search-api unreachable: {exc}"}), 502
    return (resp.text, resp.status_code, {"Content-Type": resp.headers.get("Content-Type", "application/json")})


@search_bp.route("/api/indices-proxy", methods=["GET"])
def indices_proxy():
    """Forward the language to the FastAPI indices-listing endpoint."""
    lang = request.args.get("lang")
    try:
        resp = httpx.get(
            f"{SEARCH_API_URL}/api/indices",
            params={"lang": lang} if lang else None,
            timeout=PROXY_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        return jsonify({"success": False, "message": f"search-api unreachable: {exc}"}), 502
    return (resp.text, resp.status_code, {"Content-Type": resp.headers.get("Content-Type", "application/json")})


@search_bp.route("/api/rag-proxy", methods=["POST"])
def rag_proxy():
    """Forward the JSON body to the FastAPI RAG endpoint."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = httpx.post(
            f"{SEARCH_API_URL}/api/rag",
            json=payload,
            timeout=RAG_PROXY_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        return jsonify({"success": False, "message": f"search-api unreachable: {exc}"}), 502
    return (resp.text, resp.status_code, {"Content-Type": resp.headers.get("Content-Type", "application/json")})


@search_bp.route("/api/facets-proxy", methods=["POST"])
def facets_proxy():
    """Forward the JSON body to the FastAPI facets endpoint."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = httpx.post(
            f"{SEARCH_API_URL}/api/facets",
            json=payload,
            timeout=PROXY_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        return jsonify({"success": False, "message": f"search-api unreachable: {exc}"}), 502
    return (resp.text, resp.status_code, {"Content-Type": resp.headers.get("Content-Type", "application/json")})


def _read_history() -> list:
    """Saved queries in file order (oldest first); empty when the file is absent."""
    try:
        text = SEARCH_HISTORY_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [line for line in text.splitlines() if line.strip()]


def _write_history(queries: list) -> None:
    """Rewrite the history file atomically (temp file + rename)."""
    SEARCH_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=SEARCH_HISTORY_FILE.parent, prefix=".search-history-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("".join(q + "\n" for q in queries))
    os.chmod(tmp, 0o644)   # mkstemp creates 0600: keep the file readable from the host
    os.replace(tmp, SEARCH_HISTORY_FILE)


@search_bp.route("/api/search-history", methods=["GET", "POST", "DELETE"])
def search_history():
    """List (newest first), add (appended if absent) or delete a saved query."""
    with _history_lock:
        queries = _read_history()
        if request.method != "GET":
            payload = request.get_json(silent=True) or {}
            query = " ".join(str(payload.get("query", "")).split())
            if not query:
                return jsonify({"success": False, "message": "empty query"}), 400
            if request.method == "POST" and query not in queries:
                queries.append(query)
                _write_history(queries)
            elif request.method == "DELETE" and query in queries:
                queries = [q for q in queries if q != query]
                _write_history(queries)
    return jsonify({"queries": queries[::-1]})
