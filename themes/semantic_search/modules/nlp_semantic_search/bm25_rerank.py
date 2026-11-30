"""BM25 first-stage + Elastic Rerank (or bge-reranker-v2-m3 for FR) second-stage.

Uses the ``retriever`` API: a `standard` retriever (BM25) wrapped by a `text_similarity_reranker`
retriever that re-orders the top-N candidates.
"""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG
from .bm25 import build_bm25_query


RERANK_WINDOW = 20        # plancher (petit n)
RERANK_WINDOW_MAX = 100   # plafond (borne de latence sur le champ court rerank_text)
RERANK_OVERSAMPLE = 3     # pool candidat = oversample × size demandé


def rerank_window(size: int) -> int:
    """Taille du pool candidat soumis au reranker : sur-échantillonne la taille
    demandée pour que le cross-encoder puisse promouvoir des documents classés
    sous le top-n par la 1ʳᵉ étape. Plancher RERANK_WINDOW, plafond RERANK_WINDOW_MAX."""
    return min(RERANK_WINDOW_MAX, max(RERANK_WINDOW, size * RERANK_OVERSAMPLE))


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
        window: Optional[int] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """``window`` : documents soumis au reranker (défaut ``rerank_window(size)``)."""
        index = self._index_for(lang, index)
        inference_id = "rerank-fr" if lang == "fr" else "rerank-en"
        rr_window = window or rerank_window(size)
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
                    "rank_window_size": rr_window,
                }
            },
            "highlight": HIGHLIGHT_CFG,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self._rerank_search(index=index, body=body)
        if debug:
            bm25_body = {
                "size": rr_window,
                "query": build_bm25_query(query, filters_clauses),
                "_source": {"excludes": ["body_semantic"]},
            }
            bm25_resp = self.es.search(index=index, body=bm25_body)
            self.debug_steps = [
                self._make_step(
                    f"Stage 1 — BM25 first stage (isolated, top {rr_window})",
                    index, bm25_body, bm25_resp, final=False,
                ),
                self._make_step(
                    f"Stage 2 — text_similarity_reranker '{inference_id}' (final)",
                    index, body, resp, final=True,
                ),
            ]
        return self._format_hits(resp)
