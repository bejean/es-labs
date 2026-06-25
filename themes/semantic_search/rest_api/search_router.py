"""POST /api/search router — dispatches to the 4 retrieval modes."""
import logging
import time
from typing import Optional

from elasticsearch import Elasticsearch
from fastapi import APIRouter, HTTPException, Query

from models import (
    FacetsRequest,
    FacetsResponse,
    RagRequest,
    RagResponse,
    SearchRequest,
    SearchResponse,
)
from rag import (
    LLM_MODEL,
    LlmNotConfigured,
    default_system_prompt,
    fetch_passages,
    generate_answer,
    list_servers,
    models_for_server,
)
from themes.semantic_search.modules.nlp_semantic_search.base_semantic_search import (
    BaseSemanticSearch,
)
from themes.semantic_search.modules.nlp_semantic_search.facets import (
    build_facets_body,
    parse_facets,
)
from themes.semantic_search.modules.nlp_semantic_search.factory import (
    NlpSemanticSearchFactory,
)


logger = logging.getLogger(__name__)
router = APIRouter(tags=["semantic_search"])

# Holder set by rest_api.py at startup so handlers can reach the singleton client.
_es_client: Optional[Elasticsearch] = None


def set_es_client(client: Elasticsearch) -> None:
    global _es_client
    _es_client = client


def _detect_lang(es: Elasticsearch, text: str) -> str:
    """Call lang_ident_model_1 to detect 'en' or 'fr'; fall back to 'en'."""
    try:
        resp = es.perform_request(
            "POST",
            "/_ml/trained_models/lang_ident_model_1/_infer",
            headers={"accept": "application/json", "content-type": "application/json"},
            body={"docs": [{"text": text}]},
        )
        body = resp.body if hasattr(resp, "body") else resp
        predicted = body["inference_results"][0].get("predicted_value", "")
        if predicted in ("en", "fr"):
            return predicted
        logger.info("lang_ident returned '%s' — falling back to 'en'", predicted)
    except Exception as exc:  # noqa: BLE001
        logger.warning("lang detection failed (%s) — defaulting to 'en'", exc)
    return "en"


@router.post("/api/search", response_model=SearchResponse)
async def search(req: SearchRequest):
    if _es_client is None:
        raise HTTPException(status_code=503, detail="Elasticsearch client not initialized")

    lang = req.lang
    if lang == "auto":
        lang = _detect_lang(_es_client, req.query)

    try:
        retriever = NlpSemanticSearchFactory.build(req.mode, es_client=_es_client)
    except (NotImplementedError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    started = time.perf_counter()
    try:
        hits, total = retriever.search(
            query=req.query,
            lang=lang,
            size=req.size,
            filters=req.filters.dict(exclude_none=True) if req.filters else None,
            debug=req.debug,
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("search failed")
        raise HTTPException(status_code=500, detail=f"search failed: {exc}") from exc
    took_ms = int((time.perf_counter() - started) * 1000)

    debug = None
    if req.debug:
        debug = {"lang": lang, "index": retriever._index_for(lang), "steps": []}
        if req.lang == "auto":
            debug["steps"].append({
                "label": "Language detection",
                "request": "POST /_ml/trained_models/lang_ident_model_1/_infer",
                "query": {"docs": [{"text": req.query}]},
                "result": {"predicted": lang},
            })
        debug["steps"].extend(retriever.debug_steps or [])

    return SearchResponse(
        hits=hits, total=total, mode=req.mode, lang=lang, took_ms=took_ms, debug=debug
    )


@router.post("/api/rag", response_model=RagResponse)
async def rag(req: RagRequest):
    if _es_client is None:
        raise HTTPException(status_code=503, detail="Elasticsearch client not initialized")

    lang = req.lang
    if lang == "auto":
        lang = _detect_lang(_es_client, req.query)

    try:
        retriever = NlpSemanticSearchFactory.build(req.retrieval_mode, es_client=_es_client)
    except (NotImplementedError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    started = time.perf_counter()
    try:
        hits, _total = retriever.search(
            query=req.query,
            lang=lang,
            size=req.size,
            filters=req.filters.dict(exclude_none=True) if req.filters else None,
            debug=req.debug,
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("rag retrieval failed")
        raise HTTPException(status_code=500, detail=f"retrieval failed: {exc}") from exc

    index = retriever._index_for(lang)
    passages, citations = fetch_passages(_es_client, index, hits)

    try:
        answer, model, prompts = generate_answer(
            req.query, lang, passages,
            instruction=req.instruction, system_prompt=req.system_prompt,
            model_id=req.model, server_id=req.server,
        )
    except LlmNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    took_ms = int((time.perf_counter() - started) * 1000)

    debug = None
    if req.debug:
        debug = {
            "lang": lang,
            "index": index,
            "steps": retriever.debug_steps or [],
            "rag": {
                "retrieval_mode": req.retrieval_mode,
                "size": req.size,
                "model": model,
                "server": req.server or "",
                "endpoint": prompts.get("base_url", ""),
                "instruction": req.instruction or "",
                "system_prompt": prompts["system_prompt"],
                "user_prompt": prompts["user_prompt"],
                "messages": prompts.get("messages", []),
            },
        }

    return RagResponse(
        answer=answer,
        citations=citations,
        retrieval_mode=req.retrieval_mode,
        lang=lang,
        took_ms=took_ms,
        model=model,
        debug=debug,
    )


@router.get("/api/rag/default-prompt")
async def rag_default_prompt():
    """Default RAG system prompt template (raw, keeps the {lang_name} token)."""
    return {"system_prompt": default_system_prompt()}


@router.get("/api/rag/servers")
async def rag_servers():
    """LLM servers for the UI (Ollama hosts ∪ remote providers) + default id."""
    return list_servers()


@router.get("/api/rag/models")
async def rag_models(server: Optional[str] = Query(None)):
    """Selectable RAG models for ``server`` (Ollama host or provider) + env default."""
    return {"default": LLM_MODEL, "models": models_for_server(server)}


@router.post("/api/facets", response_model=FacetsResponse)
async def facets(req: FacetsRequest):
    if _es_client is None:
        raise HTTPException(status_code=503, detail="Elasticsearch client not initialized")
    lang = req.lang if req.lang != "auto" else _detect_lang(_es_client, req.query)
    index = BaseSemanticSearch._index_for(lang)
    filters = req.filters.dict(exclude_none=True) if req.filters else None
    body = build_facets_body(req.query, filters)
    try:
        resp = _es_client.search(index=index, body=body)
    except Exception as exc:  # noqa: BLE001
        logger.exception("facets failed")
        raise HTTPException(status_code=500, detail=f"facets failed: {exc}") from exc
    data = parse_facets(resp)
    return FacetsResponse(**data, lang=lang)
