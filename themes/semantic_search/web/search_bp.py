"""Flask blueprint for the blog search comparison UI.

The browser talks to Flask (port 5001) which proxies the JSON payload to the
FastAPI backend (port 8001) — avoids exposing the backend cross-origin and
keeps a single auth surface inside the container network.
"""
import os

import httpx
from flask import Blueprint, current_app, jsonify, render_template, request


SEARCH_API_URL = os.environ.get("SEARCH_API_URL", "http://search_api:8001")
PROXY_TIMEOUT_SECONDS = 60.0
RAG_PROXY_TIMEOUT_SECONDS = 120.0
DEFAULT_PROMPT_TIMEOUT_SECONDS = 5.0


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


@search_bp.route("/")
def index():
    servers = _fetch_servers()
    default_kind = next((s["kind"] for s in servers["servers"]
                         if s["id"] == servers["default"]), None)
    models = _fetch_models(servers["default"], default_kind)
    return render_template("index.html", api_base=SEARCH_API_URL,
                           default_system_prompt=_fetch_default_system_prompt(),
                           rag_servers=servers["servers"],
                           rag_default_server=servers["default"],
                           rag_models=models["models"],
                           rag_default_model=models["default"])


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
