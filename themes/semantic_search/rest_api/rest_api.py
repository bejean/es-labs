"""FastAPI app for the *semantic_search* family (blog search prototype).

Exposes `POST /api/search` with four retrieval modes — `bm25`, `bm25_rerank`,
`semantic` and `hybrid` — over the bilingual blog corpus indexed under
`blog-en` and `blog-fr`.

The 4 retrievers live under `themes/semantic_search/modules/nlp_semantic_search/`
and are built via `NlpSemanticSearchFactory`.
"""
import logging
import os
import time
from contextlib import asynccontextmanager

from elasticsearch import Elasticsearch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from search_router import router as search_router
from search_router import set_es_client
from proxy_router import router as proxy_router


logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

startup_time = time.time()


def _build_es_client() -> Elasticsearch:
    host = os.environ.get("ES_HOST", "http://elasticsearch:9200")
    password = os.environ.get("ES_PASSWORD", "elastic")
    return Elasticsearch(
        host,
        basic_auth=("elastic", password),
        verify_certs=False,
        request_timeout=60,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Semantic Search API…")
    es = _build_es_client()
    set_es_client(es)
    try:
        info = es.info()
        logger.info("Connected to Elasticsearch %s (cluster=%s)",
                    info["version"]["number"], info["cluster_name"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("Elasticsearch not reachable at startup: %s", exc)
    yield
    logger.info("Shutting down Semantic Search API…")
    es.close()


app = FastAPI(
    title="ElasticStack Lab — Semantic Search API",
    description="Bilingual (EN/FR) blog search prototype: bm25, bm25_rerank, semantic, hybrid.",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"success": False, "message": exc.detail, "error_code": f"HTTP_{exc.status_code}"},
    )


@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    logger.error("Unhandled exception: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"success": False, "message": "Internal server error", "error_code": "INTERNAL_ERROR"},
    )


@app.get("/api/health", tags=["Health"])
async def health_check():
    return {
        "success": True,
        "status": "healthy",
        "uptime_seconds": time.time() - startup_time,
    }


app.include_router(search_router)
app.include_router(proxy_router)
