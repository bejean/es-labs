"""POST /api/search router — dispatches to the 4 retrieval modes."""
import fnmatch
import logging
import time
from typing import Optional

from elasticsearch import Elasticsearch
from fastapi import APIRouter, HTTPException, Query

from models import (
    FacetsRequest,
    FacetsResponse,
    MarkSemanticRequest,
    MarkSemanticResponse,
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

# Modes whose ES ``_score`` is already the cross-encoder relevance (reranked).
RERANK_MODES = {"bm25_rerank", "hybrid_rerank"}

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


def _resolve_index(lang: str, index: Optional[str]) -> str:
    """Return the concrete index to query for ``lang``.

    ``None`` → the configured multi-target default (direct API). A provided
    ``index`` must match one of the ``CRAWL_INDEX_{lang}`` patterns, else 400 —
    prevents querying an arbitrary index through the API.
    """
    if not index:
        return BaseSemanticSearch._index_for(lang)
    patterns = BaseSemanticSearch._index_patterns_for(lang)
    if not any(fnmatch.fnmatch(index, p) for p in patterns):
        raise HTTPException(
            status_code=400,
            detail=f"index '{index}' does not match any {lang} pattern {patterns}",
        )
    return index


@router.get("/api/indices")
async def indices(lang: str = Query(..., pattern="^(en|fr)$")):
    """List existing indices matching the ``CRAWL_INDEX_{lang}`` patterns."""
    if _es_client is None:
        raise HTTPException(status_code=503, detail="Elasticsearch client not initialized")
    patterns = BaseSemanticSearch._index_patterns_for(lang)
    try:
        resp = _es_client.cat.indices(
            index=",".join(patterns), h="index", s="index:asc",
            format="json", expand_wildcards="open",
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("indices listing failed")
        raise HTTPException(status_code=500, detail=f"indices listing failed: {exc}") from exc
    return {"indices": [r["index"] for r in resp]}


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

    index = _resolve_index(lang, req.index)

    started = time.perf_counter()
    try:
        hits, total = retriever.search(
            query=req.query,
            lang=lang,
            size=req.size,
            filters=req.filters.dict(exclude_none=True) if req.filters else None,
            index=index,
            debug=req.debug,
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("search failed")
        raise HTTPException(status_code=500, detail=f"search failed: {exc}") from exc

    # Attach the cross-encoder relevance per hit (evidence to evaluate results).
    # Rerank modes already carry it as ``_score``; others get one scoring pass.
    if req.mode in RERANK_MODES:
        for h in hits:
            h["rerank_score"] = h["score"]
    else:
        inference_id = "rerank-fr" if lang == "fr" else "rerank-en"
        scores = retriever.rerank_scores(
            inference_id, req.query, [h.get("_rerank_text") for h in hits]
        )
        for h, s in zip(hits, scores):
            h["rerank_score"] = s
    took_ms = int((time.perf_counter() - started) * 1000)

    debug = None
    if req.debug:
        debug = {"lang": lang, "index": index, "steps": []}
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


@router.post("/api/mark-semantic", response_model=MarkSemanticResponse)
async def mark_semantic(req: MarkSemanticRequest):
    """Wrap the query's lexical matches in ``<mark>`` for one document's passages.

    Case/accent/gender-number-lenient marking via a single ``_analyze`` call (no
    ML, index-independent → no ``index`` needed). Called on demand by the UI when
    the user expands a hit's full semantic passage.
    """
    if _es_client is None:
        raise HTTPException(status_code=503, detail="Elasticsearch client not initialized")
    lang = req.lang if req.lang != "auto" else "en"
    return MarkSemanticResponse(
        snippets=BaseSemanticSearch.mark_lexical(_es_client, lang, req.query, req.snippets)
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

    index = _resolve_index(lang, req.index)

    started = time.perf_counter()
    try:
        hits, _total = retriever.search(
            query=req.query,
            lang=lang,
            size=req.size,
            filters=req.filters.dict(exclude_none=True) if req.filters else None,
            index=index,
            debug=req.debug,
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("rag retrieval failed")
        raise HTTPException(status_code=500, detail=f"retrieval failed: {exc}") from exc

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
async def rag_models(server: Optional[str] = Query(None), kind: Optional[str] = Query(None)):
    """Selectable RAG models for ``(kind, server)`` + env default.

    ``kind`` disambiguates a server id shared across backends (Ollama/vLLM/
    llama.cpp/remote); omitted → id-only probing (backward compatible).
    """
    return {"default": LLM_MODEL, "models": models_for_server(server, kind)}


@router.post("/api/facets", response_model=FacetsResponse)
async def facets(req: FacetsRequest):
    if _es_client is None:
        raise HTTPException(status_code=503, detail="Elasticsearch client not initialized")
    lang = req.lang if req.lang != "auto" else "en"
    index = _resolve_index(lang, req.index)
    filters = req.filters.dict(exclude_none=True) if req.filters else None
    body = build_facets_body(req.query, filters)
    try:
        resp = _es_client.search(index=index, body=body)
    except Exception as exc:  # noqa: BLE001
        logger.exception("facets failed")
        raise HTTPException(status_code=500, detail=f"facets failed: {exc}") from exc
    data = parse_facets(resp)
    return FacetsResponse(**data, lang=lang)
