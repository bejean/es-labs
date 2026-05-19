"""RRF-fused BM25 + semantic retrieval.

Two `standard` retrievers (BM25 and `semantic`) are combined by an `rrf`
retriever so the ranking blends keyword and dense-vector signals.
"""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG
from .bm25 import build_bm25_query


RRF_RANK_WINDOW = 50
RRF_RANK_CONSTANT = 60


class HybridRetriever(BaseSemanticSearch):
    def search(
        self,
        *,
        query: str,
        lang: str,
        size: int = 10,
        filters: Optional[Dict[str, Any]] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        index = self._index_for(lang)
        filters_clauses = self._build_filters(filters)
        bm25_query = build_bm25_query(query, filters_clauses)
        semantic_clause = {"semantic": {"field": "body_semantic", "query": query}}
        if filters_clauses:
            semantic_query = {"bool": {"must": [semantic_clause], "filter": filters_clauses}}
        else:
            semantic_query = semantic_clause

        body = {
            "size": size,
            "retriever": {
                "rrf": {
                    "retrievers": [
                        {"standard": {"query": bm25_query}},
                        {"standard": {"query": semantic_query}},
                    ],
                    "rank_window_size": RRF_RANK_WINDOW,
                    "rank_constant": RRF_RANK_CONSTANT,
                }
            },
            "highlight": HIGHLIGHT_CFG,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self.es.search(index=index, body=body)
        return self._format_hits(resp)
