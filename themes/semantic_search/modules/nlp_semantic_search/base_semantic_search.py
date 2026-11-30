"""Base class for the four blog search retrievers."""
import bisect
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

# Same lexical ``body`` snippet, plus the native semantic highlighter on
# ``body_semantic``: returns the field's chunks best aligned with the query,
# ordered by score — i.e. the passage(s) that made the document rank.
HIGHLIGHT_CFG_SEMANTIC = {
    **HIGHLIGHT_CFG,
    "fields": {
        **HIGHLIGHT_CFG["fields"],
        "body_semantic": {"type": "semantic", "number_of_fragments": 3, "order": "score"},
    },
}


# "Lexical lenient" ``_analyze`` chains used by ``mark_lexical`` to decide, term
# by term, whether a passage shares *words* with the query (large sense: case-,
# accent- and gender/number-insensitive). Validated on the cluster. Note: the
# chain adds ``asciifolding`` — absent from the built-in index analyzer — so the
# marking is deliberately a bit more tolerant than the index scoring (matches the
# requested accent insensitivity). ``_analyze`` consumes no ML.
ANALYZE_CHAIN_FR = {
    "tokenizer": "standard",
    "filter": [
        "lowercase",
        "asciifolding",
        {"type": "elision", "articles": ["l", "d", "qu", "j", "n", "s", "t", "c", "m"],
         "articles_case": True},
        {"type": "stop", "stopwords": "_french_"},
        {"type": "stemmer", "language": "light_french"},
    ],
}
ANALYZE_CHAIN_EN = {
    "tokenizer": "standard",
    "filter": [
        "lowercase",
        "asciifolding",
        {"type": "stop", "stopwords": "_english_"},
        {"type": "stemmer", "language": "english"},
    ],
}


# index (chaîne passée à ES) → True si tous ses champs body_semantic sont denses.
_DENSE_BY_INDEX: Dict[str, bool] = {}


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
        if filters.get("section"):  # rubrique = 1er segment du chemin (search_proxy, /compare)
            out["section"] = {"terms": {"url_path_dir1.keyword": filters["section"]}}
        if filters.get("years"):
            out["years"] = {"bool": {"minimum_should_match": 1, "should": [
                {"range": {"publication_date": {"gte": f"{y}-01-01", "lt": f"{y + 1}-01-01"}}}
                for y in filters["years"]
            ]}}
        return out

    @staticmethod
    def _build_filters(filters: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return list(BaseSemanticSearch._filter_clauses_by_facet(filters).values())

    def _is_dense(self, index: str) -> bool:
        """``body_semantic`` dense (text_embedding : bge-m3, e5) dans tous les index visés ?"""
        if index not in _DENSE_BY_INDEX:
            try:
                resp = self.es.indices.get_field_mapping(index=index, fields="body_semantic")
                types = [
                    (fm.get("mapping", {}).get("body_semantic", {}).get("model_settings") or {}).get("task_type")
                    for v in resp.body.values() for fm in v.get("mappings", {}).values()
                ]
                _DENSE_BY_INDEX[index] = bool(types) and all(t == "text_embedding" for t in types)
            except Exception as exc:  # noqa: BLE001 - en cas de doute, requête `semantic`
                logger.warning("body_semantic mapping lookup failed for %s (%s)", index, exc)
                return False
        return _DENSE_BY_INDEX[index]

    def _semantic_leg(self, query: str, filters_clauses, index: str, k: int) -> Dict[str, Any]:
        """Jambe sémantique d'un retriever parent (rerank, RRF), qui doit fournir ``k`` candidats.

        Sur un ``semantic_text`` dense, la requête ``semantic`` règle le ``k`` de son kNN
        sur le ``size`` de la requête de 1er niveau, pas sur la fenêtre du retriever
        parent : un reranker de fenêtre 60 ne recevait que ``size`` candidats, la
        fusion RRF aussi. La requête ``knn`` prend un ``k`` explicite et donne le même
        classement à ``k`` égal ; ses filtres vont dans ``knn.filter`` (pré-filtre :
        un ``bool.filter`` autour du ``knn`` filtrerait après coup). En sparse (ELSER),
        ``semantic`` n'a pas de ``k`` et reste utilisée.
        """
        if self._is_dense(index):
            knn: Dict[str, Any] = {"field": "body_semantic", "k": k,
                                   "query_vector_builder": {"text_embedding": {"model_text": query}}}
            if filters_clauses:
                knn["filter"] = filters_clauses
            return {"knn": knn}
        semantic_clause = {"semantic": {"field": "body_semantic", "query": query}}
        if filters_clauses:
            return {"bool": {"must": [semantic_clause], "filter": filters_clauses}}
        return semantic_clause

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
                # Passages of ``body_semantic`` responsible for the match (semantic
                # highlighter, chunk-level, no <mark>). Empty for lexical modes.
                "semantic_snippets": h.get("highlight", {}).get("body_semantic") or [],
                # Cross-encoder relevance, filled by the router. Internal
                # ``_rerank_text`` feeds that scoring pass (dropped on serialization).
                "rerank_score": None,
                "_rerank_text": src.get("rerank_text"),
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
                # Défaut ES : un reranker posé sur un `rrf` sans aucun candidat (filtre qui
                # n'admet aucun document) répond 400 « [rank] requires [size] greater than
                # [0] » au lieu d'une liste vide. On rend la réponse vide attendue.
                if exc.status_code == 400 and "[rank] requires [size] greater than [0]" in str(exc):
                    return {"took": 0, "hits": {"total": {"value": 0, "relation": "eq"}, "hits": []}}
                transient = exc.status_code == 409 and "text_similarity_reranker" in message
                if not transient or attempt == RERANK_RETRY_ATTEMPTS - 1:
                    raise
                logger.warning(
                    "rerank inference unavailable (409), retry %d/%d",
                    attempt + 1, RERANK_RETRY_ATTEMPTS - 1,
                )
                time.sleep(RERANK_RETRY_BACKOFF * (attempt + 1))

    def rerank_scores(
        self, inference_id: str, query: str, texts: List[Optional[str]]
    ) -> List[Optional[float]]:
        """Cross-encoder relevance of ``query`` against each text (``_inference/rerank``).

        Returns a list aligned with ``texts`` (``relevance_score`` per input, mapped
        back by ``index``). Tolerant: any failure (missing endpoint — cf. the
        ``rerank-fr`` incident — empty input, transport error) yields all ``None``
        so the search still succeeds. Empty/blank texts are scored ``None`` too.
        """
        out: List[Optional[float]] = [None] * len(texts)
        payload = [(i, t) for i, t in enumerate(texts) if t and t.strip()]
        if not payload:
            return out
        try:
            resp = self.es.perform_request(
                "POST",
                f"/_inference/rerank/{inference_id}",
                headers={"accept": "application/json", "content-type": "application/json"},
                body={"query": query, "input": [t for _, t in payload]},
            )
            body = resp.body if hasattr(resp, "body") else resp
            for entry in body.get("rerank", []):
                pos = entry.get("index")
                if pos is not None and 0 <= pos < len(payload):
                    out[payload[pos][0]] = float(entry["relevance_score"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("rerank scoring failed (%s) — hits left unscored", exc)
        return out

    @staticmethod
    def mark_lexical(es, lang: str, query: str, snippets: List[str]) -> List[str]:
        """Wrap each snippet's query-term surface spans in ``<mark>`` via ``_analyze``.

        Runs the language-appropriate lenient chain (``ANALYZE_CHAIN_{FR,EN}``)
        over ``[query, *snippets]`` in a single ``_analyze`` call. With ``text`` as
        an array, offsets come back global and continuous with a 1-char gap between
        elements, so ``base_k = Σ(len of previous elements) + k`` maps every token
        to its element. The query's stems are element 0; a snippet token whose stem
        is one of them gets its surface span wrapped in ``<mark>`` in the raw text.

        Tolerant like :meth:`rerank_scores`: any failure returns the snippets
        unchanged (never a 500, silent fallback). ``_analyze`` consumes no ML.
        """
        if not snippets:
            return snippets
        chain = ANALYZE_CHAIN_FR if lang == "fr" else ANALYZE_CHAIN_EN
        texts = [query, *snippets]
        # Per-element base offset (one separator char between array elements).
        bases: List[int] = []
        acc = 0
        for t in texts:
            bases.append(acc)
            acc += len(t) + 1
        try:
            resp = es.perform_request(
                "POST",
                "/_analyze",
                headers={"accept": "application/json", "content-type": "application/json"},
                body={**chain, "text": texts},
            )
            body = resp.body if hasattr(resp, "body") else resp
            tokens = body.get("tokens", [])

            def element_of(start: int) -> int:
                return bisect.bisect_right(bases, start) - 1

            query_stems = {
                tok["token"] for tok in tokens if element_of(tok["start_offset"]) == 0
            }
            # (local_start, local_end) spans to mark, per snippet (element k → k-1).
            spans: List[List[Tuple[int, int]]] = [[] for _ in snippets]
            for tok in tokens:
                k = element_of(tok["start_offset"])
                if k >= 1 and tok["token"] in query_stems:
                    base = bases[k]
                    spans[k - 1].append((tok["start_offset"] - base, tok["end_offset"] - base))

            out: List[str] = []
            for snip, snip_spans in zip(snippets, spans):
                if not snip_spans:
                    out.append(snip)
                    continue
                parts: List[str] = []
                cursor = 0
                for s, e in sorted(snip_spans):
                    if s < cursor:  # overlapping token — skip to keep marks well-formed
                        continue
                    parts.append(snip[cursor:s])
                    parts.append("<mark>")
                    parts.append(snip[s:e])
                    parts.append("</mark>")
                    cursor = e
                parts.append(snip[cursor:])
                out.append("".join(parts))
            return out
        except Exception as exc:  # noqa: BLE001
            logger.warning("lexical marking failed (%s) — snippets left unmarked", exc)
            return snippets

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
