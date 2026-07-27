"""Pure semantic retrieval against the `body_semantic` (semantic_text) field.

`semantic_text` automatically applies the inference endpoint configured on the
field (ELSER for `blog-en`, multilingual-E5 for `blog-fr`) on both index and
query side.
"""
from typing import Any, Dict, Optional, Tuple, List

from .base_semantic_search import BaseSemanticSearch, HIGHLIGHT_CFG_SEMANTIC


def build_semantic_query(query: str, filters_clauses):
    semantic_clause = {"semantic": {"field": "body_semantic", "query": query}}
    if filters_clauses:
        return {"bool": {"must": [semantic_clause], "filter": filters_clauses}}
    return semantic_clause


class SemanticRetriever(BaseSemanticSearch):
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
            "query": build_semantic_query(query, self._build_filters(filters)),
            "highlight": HIGHLIGHT_CFG_SEMANTIC,
            "_source": {"excludes": ["body_semantic"]},
        }
        resp = self.es.search(index=index, body=body)
        if debug:
            self.debug_steps = [
                self._make_step("Semantic body_semantic (final)", index, body, resp, final=True)
            ]
        return self._format_hits(resp)
