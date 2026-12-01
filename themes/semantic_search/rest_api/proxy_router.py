"""/api/proxy/* — multi-engine comparison (ES / OpenSearch / Solr) for the /compare page.

Thin HTTP layer over the `themes.search_proxy` adapters (docs/specs-search-multi-backend.md).
RAG generation reuses `rag.generate_answer` unchanged; only the full texts are read
through `backend.fetch`. Handlers are sync (`def`): the adapters use blocking urllib,
so FastAPI runs them in its threadpool and the UI columns load in parallel.
"""
import logging
import time
from functools import lru_cache
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from rag import LlmNotConfigured, generate_answer
from themes.search_proxy.backends import ENGINES, SearchBackend, build_backend
from themes.search_proxy.rag import build_passages

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/proxy", tags=["Multi-engine"])

Engine = Literal["es", "os", "solr", "solr-chunks"]
Approach = Literal["bm25", "semantic", "hybrid"]
RerankInput = Literal["title_meta", "firstp", "maxp"]   # texte reranké (spec §4.8)
ProxyLang = Literal["en", "fr"]


def _pattern(lang: str) -> str:
    """Indices shared by the 3 engines (bge-m3 corpus, `search_proxy ingest`)."""
    return f"crawl-semantic-m3-{lang}-*"


@lru_cache(maxsize=None)
def _backend(engine: str) -> SearchBackend:
    return build_backend(engine)


def _check_index(backend: SearchBackend, lang: str, index: str) -> None:
    """Only listed indices: an unknown name would make Solr create a new core."""
    if index not in backend.indices(_pattern(lang)):
        raise HTTPException(status_code=400, detail=f"index {index!r} absent de {backend.name}")


def _engine_error(engine: str, exc: Exception) -> HTTPException:
    logger.warning("search_proxy %s failed: %s", engine, exc)
    return HTTPException(status_code=502, detail=f"{engine} : {exc}")


class ProxyFilters(BaseModel):
    """Présélection appliquée à toutes les colonnes (OU dans une liste, ET entre listes)."""
    author: Optional[List[str]] = None
    section: Optional[List[str]] = None   # rubrique = url_path_dir1
    years: Optional[List[int]] = None


class ProxySearchRequest(BaseModel):
    engine: Engine
    approach: Approach
    rerank: bool = False
    query: str = Field(..., min_length=1, max_length=2000)
    lang: ProxyLang
    index: str
    size: int = Field(10, ge=1, le=100)
    filters: Optional[ProxyFilters] = None
    # Documents de la 1re étape soumis au rerank (défaut : rerank_window(size)).
    rerank_window: Optional[int] = Field(None, ge=1, le=100)
    # Texte soumis au reranker : titre + meta_description, FirstP ou MaxP.
    rerank_input: RerankInput = "title_meta"
    # Passage sémantique qui a motivé le match (modes semantic / hybrid), hors took_ms.
    passages: bool = False
    debug: bool = False


class ProxyHit(BaseModel):
    id: str
    title: Optional[str] = None
    url: Optional[str] = None
    score: float = 0.0
    snippet: Optional[str] = None


class ProxyRagRequest(BaseModel):
    engine: Engine
    query: str = Field(..., min_length=1, max_length=2000)
    lang: ProxyLang
    index: str
    hits: List[ProxyHit] = Field(..., min_length=1, max_length=50)
    instruction: Optional[str] = Field(None, max_length=2000)
    system_prompt: Optional[str] = Field(None, max_length=4000)
    model: Optional[str] = Field(None, max_length=128)
    server: Optional[str] = Field(None, max_length=64)


@router.get("/engines")
def engines():
    """Engines and their native / fallback / none capability matrix."""
    return {"engines": [{"id": e, "capabilities": _backend(e).capabilities()} for e in ENGINES]}


@router.get("/indices")
def indices(lang: ProxyLang = Query(...)):
    """Per engine, the comparison indices for `lang`; an unreachable engine reports `error`."""
    out: Dict[str, Dict] = {}
    for e in ENGINES:
        try:
            out[e] = {"indices": _backend(e).indices(_pattern(lang))}
        except Exception as exc:  # noqa: BLE001 - engine down → shown in the UI
            out[e] = {"indices": [], "error": str(exc)}
    return {"engines": out}


@router.get("/facets")
def facets(engine: Engine = Query(...), lang: ProxyLang = Query(...), index: str = Query(...)):
    """Valeurs de présélection (auteurs, rubriques, années) de tout l'index, pour un moteur."""
    backend = _backend(engine)
    try:
        _check_index(backend, lang, index)
        return {"engine": engine, **backend.facets(index)}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _engine_error(engine, exc) from exc


@router.post("/search")
def search(req: ProxySearchRequest):
    backend = _backend(req.engine)
    mode = f"{req.approach}_rerank" if req.rerank else req.approach
    filters = req.filters.model_dump(exclude_none=True) if req.filters else None
    try:
        _check_index(backend, req.lang, req.index)
        r = backend.search(mode, req.query, req.lang, req.index, req.size,
                           filters=filters, window=req.rerank_window, debug=req.debug,
                           rerank_input=req.rerank_input, passages=req.passages)
    except HTTPException:
        raise
    except ValueError as exc:  # fenêtre de rerank hors bornes
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise _engine_error(req.engine, exc) from exc
    out = {"engine": r.engine, "mode": r.mode, "hits": r.hits, "total": r.total,
           "took_ms": round(r.took_ms), "fallback": r.fallback}
    if "passages_ms" in r.extra:
        out["passages_ms"] = r.extra["passages_ms"]
    if req.debug:
        out["debug"] = {"steps": r.debug or [], "filters": filters,
                        "rerank_window": req.rerank_window if req.rerank else None,
                        "rerank_input": req.rerank_input if req.rerank else None,
                        "passages": req.passages}
    return out


@router.post("/rag")
def rag(req: ProxyRagRequest):
    """RAG over the hits displayed in one column (no new retrieval)."""
    backend = _backend(req.engine)
    started = time.perf_counter()
    try:
        _check_index(backend, req.lang, req.index)
        passages, citations = build_passages(backend, req.index, [h.model_dump() for h in req.hits])
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _engine_error(req.engine, exc) from exc
    try:
        answer, model, prompts = generate_answer(
            req.query, req.lang, passages,
            instruction=req.instruction, system_prompt=req.system_prompt,
            model_id=req.model, server_id=req.server,
        )
    except LlmNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "answer": answer,
        "citations": citations,
        "engine": req.engine,
        "lang": req.lang,
        "took_ms": int((time.perf_counter() - started) * 1000),
        "model": model,
        "debug": {"lang": req.lang, "rag": {"engine": req.engine, "size": len(req.hits), "model": model,
                          "server": req.server or "", "endpoint": prompts.get("base_url", ""),
                          "instruction": req.instruction or "",
                          "system_prompt": prompts["system_prompt"],
                          "user_prompt": prompts["user_prompt"],
                          "messages": prompts.get("messages", [])}},
    }
