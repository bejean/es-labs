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
    ) -> Tuple[List[Dict[str, Any]], int]:
        index = self._index_for(lang)
        inference_id = "rerank-fr" if lang == "fr" else "rerank-en"
        body = {
            "size": size,
            "retriever": {
                "text_similarity_reranker": {
                    "retriever": {
                        "standard": {
                            "query": build_bm25_query(query, self._build_filters(filters))
                        }
                    },
                    "field": "rerank_text",
                    "inference_id": inference_id,
                    "inference_text": query,
                    "rank_window_size": RERANK_WINDOW,
                }
            },
            "highlight": HIGHLIGHT_CFG,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self.es.search(index=index, body=body)
        return self._format_hits(resp)
