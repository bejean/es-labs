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

    @staticmethod
    def _index_for(lang: str) -> str:
        if lang == "fr":
            return os.environ.get("BLOG_INDEX_FR", "blog-fr")
        return os.environ.get("BLOG_INDEX_EN", "blog-en")

    @staticmethod
    def _build_filters(filters: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not filters:
            return []
        clauses: List[Dict[str, Any]] = []
        if filters.get("author"):
            clauses.append({"term": {"author": filters["author"]}})
        if filters.get("url_host"):
            clauses.append({"term": {"url_host": filters["url_host"]}})
        date_range = {}
        if filters.get("publication_date_from"):
            date_range["gte"] = filters["publication_date_from"]
        if filters.get("publication_date_to"):
            date_range["lte"] = filters["publication_date_to"]
        if date_range:
            clauses.append({"range": {"publication_date": date_range}})
        return clauses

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

    @abstractmethod
    def search(
        self,
        *,
        query: str,
        lang: str,
        size: int = 10,
        filters: Optional[Dict[str, Any]] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Run a search and return ``(hits, total)``."""
