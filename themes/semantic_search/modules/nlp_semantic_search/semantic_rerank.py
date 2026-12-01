"""Semantic first stage (`body_semantic`) + text_similarity_reranker second stage.

Same reranker as `bm25_rerank.py` / `hybrid_rerank.py` (`rerank_text` field,
`rerank-fr` / `rerank-en`, `rerank_window(size)` candidate pool), wrapped around
the pure semantic query of `semantic.py`.
"""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG_SEMANTIC
from .bm25_rerank import rerank_window, reranker_text_settings


class SemanticRerankRetriever(BaseSemanticSearch):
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
        semantic_query = self._semantic_leg(query, self._build_filters(filters), index, rr_window)
        body = {
            "size": size,
            "retriever": {
                "text_similarity_reranker": {
                    "retriever": {"standard": {"query": semantic_query}},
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
            semantic_body = {
                "size": rr_window,
                "query": semantic_query,
                "_source": {"excludes": ["body_semantic"]},
            }
            semantic_resp = self.es.search(index=index, body=semantic_body)
            self.debug_steps = [
                self._make_step(
                    f"Stage 1 — semantic first stage (isolated, top {rr_window})",
                    index, semantic_body, semantic_resp, final=False,
                ),
                self._make_step(
                    f"Stage 2 — text_similarity_reranker '{inference_id}' sur {rerank_input} (final)",
                    index, body, resp, final=True,
                ),
            ]
        return self._format_hits(resp)
