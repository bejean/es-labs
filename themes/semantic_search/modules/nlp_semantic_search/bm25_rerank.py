"""BM25 first-stage + Elastic Rerank (or bge-reranker-v2-m3 for FR) second-stage.

Uses the ``retriever`` API: a `standard` retriever (BM25) wrapped by a `text_similarity_reranker`
retriever that re-orders the top-N candidates.
"""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG
from .bm25 import build_bm25_query


RERANK_WINDOW = 20


class Bm25RerankRetriever(BaseSemanticSearch):
    def search(
        self,
        *,
        query: str,
        lang: str,
        size: int = 10,
        filters: Optional[Dict[str, Any]] = None,
        index: Optional[str] = None,
        debug: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        index = self._index_for(lang, index)
        inference_id = "rerank-fr" if lang == "fr" else "rerank-en"
        filters_clauses = self._build_filters(filters)
        body = {
            "size": size,
            "retriever": {
                "text_similarity_reranker": {
                    "retriever": {
                        "standard": {
                            "query": build_bm25_query(query, filters_clauses)
                        }
                    },
                    "field": "rerank_text",
                    "inference_id": inference_id,
                    "inference_text": query,
                    "rank_window_size": max(RERANK_WINDOW, size),
                }
            },
            "highlight": HIGHLIGHT_CFG,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self._rerank_search(index=index, body=body)
        if debug:
            bm25_body = {
                "size": RERANK_WINDOW,
                "query": build_bm25_query(query, filters_clauses),
                "_source": {"excludes": ["body_semantic"]},
            }
            bm25_resp = self.es.search(index=index, body=bm25_body)
            self.debug_steps = [
                self._make_step(
                    f"Stage 1 — BM25 first stage (isolated, top {RERANK_WINDOW})",
                    index, bm25_body, bm25_resp, final=False,
                ),
                self._make_step(
                    f"Stage 2 — text_similarity_reranker '{inference_id}' (final)",
                    index, body, resp, final=True,
                ),
            ]
        return self._format_hits(resp)
