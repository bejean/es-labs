"""RRF-fused BM25 + semantic first stage, then a second-stage reranker.

Combines `hybrid.py` (RRF fusion of BM25 + semantic) with the
`text_similarity_reranker` of `bm25_rerank.py`: the `rrf` retriever produces the
candidate pool that the reranker re-orders — the most qualitative retrieval, and
the one that feeds the RAG endpoint.
"""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG_SEMANTIC
from .bm25 import build_bm25_query
from .bm25_rerank import rerank_window, reranker_text_settings
from .hybrid import RRF_RANK_CONSTANT, RRF_RANK_WINDOW


class HybridRerankRetriever(BaseSemanticSearch):
    def search(
        self,
        *,
        query: str,
        lang: str,
        size: int = 10,
        filters: Optional[Dict[str, Any]] = None,
        index: Optional[str] = None,
        debug: bool = False,
        window: Optional[int] = None,
        rerank_input: str = "title_meta",
    ) -> Tuple[List[Dict[str, Any]], int]:
        """``window`` : documents soumis au reranker (défaut ``rerank_window(size)``) ;
        ``rerank_input`` : texte reranké, ``title_meta`` | ``firstp`` | ``maxp`` (§4.8 de la spec)."""
        index = self._index_for(lang, index)
        inference_id = "rerank-fr" if lang == "fr" else "rerank-en"
        rr_window = window or rerank_window(size)
        filters_clauses = self._build_filters(filters)
        bm25_query = build_bm25_query(query, filters_clauses)
        semantic_query = self._semantic_leg(query, filters_clauses, index, max(RRF_RANK_WINDOW, rr_window))

        rrf_retriever = {
            "rrf": {
                "retrievers": [
                    {"standard": {"query": bm25_query}},
                    {"standard": {"query": semantic_query}},
                ],
                "rank_window_size": max(RRF_RANK_WINDOW, rr_window),
                "rank_constant": RRF_RANK_CONSTANT,
            }
        }
        body = {
            "size": size,
            "retriever": {
                "text_similarity_reranker": {
                    "retriever": rrf_retriever,
                    **reranker_text_settings(rerank_input),
                    "inference_id": inference_id,
                    "inference_text": query,
                    "rank_window_size": rr_window,
                }
            },
            "highlight": HIGHLIGHT_CFG_SEMANTIC,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self._rerank_search(index=index, body=body)
        if debug:
            bm25_body = {
                "size": size,
                "query": bm25_query,
                "_source": {"excludes": ["body_semantic"]},
            }
            semantic_body = {
                "size": size,
                "query": semantic_query,
                "_source": {"excludes": ["body_semantic"]},
            }
            bm25_resp = self.es.search(index=index, body=bm25_body)
            semantic_resp = self.es.search(index=index, body=semantic_body)
            self.debug_steps = [
                self._make_step(
                    "Retriever A — BM25 (isolated)", index, bm25_body, bm25_resp, final=False
                ),
                self._make_step(
                    "Retriever B — semantic (isolated)", index, semantic_body, semantic_resp, final=False
                ),
                self._make_step(
                    f"RRF fusion + text_similarity_reranker '{inference_id}' sur {rerank_input} (final)",
                    index, body, resp, final=True,
                ),
            ]
        return self._format_hits(resp)
