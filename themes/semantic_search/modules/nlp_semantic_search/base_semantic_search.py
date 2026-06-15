"""Base class for the four blog search retrievers."""
import os
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple


HIGHLIGHT_CFG = {
    "fields": {
        "body": {"fragment_size": 200, "number_of_fragments": 1, "no_match_size": 200}
    },
    "pre_tags": ["<mark>"],
    "post_tags": ["</mark>"],
}


class BaseSemanticSearch(ABC):
    """Common helpers shared by every blog search retriever."""

    def __init__(self, es_client):
        self.es = es_client
        # Populated by ``search(..., debug=True)`` so the router can expose the
        # pipeline steps + exact ES queries. ``None`` when debug is off.
        self.debug_steps: Optional[list] = None

    @staticmethod
    def _index_for(lang: str) -> str:
        if lang == "fr":
            return os.environ.get("BLOG_INDEX_FR", "blog-fr")
        return os.environ.get("BLOG_INDEX_EN", "blog-en")

    @staticmethod
    def _filter_clauses_by_facet(filters: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        if not filters:
            return out
        if filters.get("author"):
            out["author"] = {"terms": {"author.keyword": filters["author"]}}
        if filters.get("url_host"):
            out["url_host"] = {"terms": {"url_host.keyword": filters["url_host"]}}
        if filters.get("years"):
            out["years"] = {"bool": {"minimum_should_match": 1, "should": [
                {"range": {"publication_date": {"gte": f"{y}-01-01", "lt": f"{y + 1}-01-01"}}}
                for y in filters["years"]
            ]}}
        return out

    @staticmethod
    def _build_filters(filters: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return list(BaseSemanticSearch._filter_clauses_by_facet(filters).values())

    @staticmethod
    def _format_hits(es_resp) -> Tuple[List[Dict[str, Any]], int]:
        hits = []
        for h in es_resp["hits"]["hits"]:
            src = h.get("_source", {})
            highlight = h.get("highlight", {}).get("body")
            snippet = highlight[0] if highlight else (src.get("meta_description") or "")
            author = src.get("author")
            if isinstance(author, str):
                author = [author]
            hits.append({
                "id": h["_id"],
                "title": src.get("title"),
                "url": src.get("url"),
                "snippet": snippet,
                "score": float(h["_score"]) if h.get("_score") is not None else 0.0,
                "publication_date": src.get("publication_date"),
                "author": author,
            })
        total = es_resp["hits"]["total"]
        total_value = total["value"] if isinstance(total, dict) else int(total)
        return hits, int(total_value)

    def _make_step(self, label, index, body, resp, *, final=False, limit=10):
        """Build one debug step from an executed ``_search`` response."""
        hits, total = self._format_hits(resp)
        return {
            "label": label,
            "final": final,
            "request": f"POST {index}/_search",
            "query": body,
            "es_took_ms": resp["took"],
            "total": total,
            "hits": hits[:limit],
        }

    @abstractmethod
    def search(
        self,
        *,
        query: str,
        lang: str,
        size: int = 10,
        filters: Optional[Dict[str, Any]] = None,
        debug: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Run a search and return ``(hits, total)``.

        When ``debug`` is true the retriever also populates ``self.debug_steps``
        with the pipeline steps and the exact ES queries it executed.
        """
