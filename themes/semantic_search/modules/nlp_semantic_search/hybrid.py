"""RRF-fused BM25 + semantic retrieval.

Two `standard` retrievers (BM25 and `semantic`) are combined by an `rrf`
retriever so the ranking blends keyword and dense-vector signals.
"""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG_SEMANTIC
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
        index: Optional[str] = None,
        debug: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        index = self._index_for(lang, index)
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
                    "rank_window_size": max(RRF_RANK_WINDOW, size),
                    "rank_constant": RRF_RANK_CONSTANT,
                }
            },
            "highlight": HIGHLIGHT_CFG_SEMANTIC,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self.es.search(index=index, body=body)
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
                self._make_step("RRF fusion (final)", index, body, resp, final=True),
            ]
        return self._format_hits(resp)
