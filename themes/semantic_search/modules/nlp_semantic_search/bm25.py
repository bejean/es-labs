"""BM25 baseline retriever: standard analyzer + multi_match over the textual fields."""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG


def build_bm25_query(query: str, filters_clauses):
    must = {
        "multi_match": {
            "query": query,
            "fields": ["title^3", "meta_description^2", "headings^2", "body"],
            "type": "best_fields",
        }
    }
    if filters_clauses:
        return {"bool": {"must": [must], "filter": filters_clauses}}
    return must


class Bm25Retriever(BaseSemanticSearch):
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
        body = {
            "size": size,
            "query": build_bm25_query(query, self._build_filters(filters)),
            "highlight": HIGHLIGHT_CFG,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self.es.search(index=index, body=body)
        if debug:
            self.debug_steps = [
                self._make_step("BM25 multi_match (final)", index, body, resp, final=True)
            ]
        return self._format_hits(resp)
