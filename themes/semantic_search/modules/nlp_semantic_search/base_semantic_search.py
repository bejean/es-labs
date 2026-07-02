"""Base class for the four blog search retrievers."""
import json
import logging
import os
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from elasticsearch import ApiError

logger = logging.getLogger(__name__)

# Retry budget for the transient reranker-inference 409 (see _rerank_search).
RERANK_RETRY_ATTEMPTS = 3
RERANK_RETRY_BACKOFF = 0.6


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
    def _index_patterns_for(lang: str) -> List[str]:
        """Index names/glob patterns configured for ``lang`` (``CRAWL_INDEX_{EN,FR}``).

        The env value is a JSON array of names/patterns
        (e.g. ``["crawl-semantic-*-fr-*"]``). A bare string is accepted for
        backward compatibility with the former single-value form.
        """
        default = "crawl-semantic-fr-*" if lang == "fr" else "crawl-semantic-en-*"
        raw = os.environ.get("CRAWL_INDEX_FR" if lang == "fr" else "CRAWL_INDEX_EN", default)
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            parsed = raw
        if isinstance(parsed, str):
            patterns = [parsed]
        else:
            patterns = [str(p).strip() for p in parsed if str(p).strip()]
        return patterns or [default]

    @staticmethod
    def _index_for(lang: str, index: Optional[str] = None) -> str:
        """Resolve the ES search target for ``lang``.

        When ``index`` is provided (a concrete index picked in the UI), it is
        returned as-is. Otherwise every configured pattern is joined into a
        multi-target string — keeps a working default for the direct API.
        """
        if index:
            return index
        return ",".join(BaseSemanticSearch._index_patterns_for(lang))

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

    def _rerank_search(self, *, index: str, body: Dict[str, Any]):
        """Run a ``text_similarity_reranker`` search, retrying the transient 409.

        When the rerank ML deployment is briefly unavailable (cluster restart,
        adaptive-allocation re-plan), ES surfaces a ``409 status_exception`` from
        the ``text_similarity_reranker`` retriever. The deployment recovers within
        seconds, so we retry with a short linear backoff. Any other error — and the
        final attempt — propagates unchanged.
        """
        for attempt in range(RERANK_RETRY_ATTEMPTS):
            try:
                return self.es.search(index=index, body=body)
            except ApiError as exc:
                message = str(getattr(exc, "message", "") or exc)
                transient = exc.status_code == 409 and "text_similarity_reranker" in message
                if not transient or attempt == RERANK_RETRY_ATTEMPTS - 1:
                    raise
                logger.warning(
                    "rerank inference unavailable (409), retry %d/%d",
                    attempt + 1, RERANK_RETRY_ATTEMPTS - 1,
                )
                time.sleep(RERANK_RETRY_BACKOFF * (attempt + 1))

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
        index: Optional[str] = None,
        debug: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Run a search and return ``(hits, total)``.

        When ``debug`` is true the retriever also populates ``self.debug_steps``
        with the pipeline steps and the exact ES queries it executed.
        """
