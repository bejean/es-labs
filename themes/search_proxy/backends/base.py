"""Interface commune des adaptateurs de moteurs (cf. spec §4)."""
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set

from .passages import embed, nearest_sentences
from .rerank_input import RERANK_INPUTS, firstp_text

# Modes communs, mêmes noms que le prototype themes/semantic_search.
MODES = ("bm25", "semantic", "hybrid", "bm25_rerank", "semantic_rerank", "hybrid_rerank")
# Modes dont le classement fait intervenir les vecteurs : seuls à recevoir un passage sémantique.
SEMANTIC_MODES = ("semantic", "semantic_rerank", "hybrid", "hybrid_rerank")

# Valeurs de capacité : la brique est native, remplacée par l'application
# (marquée `fallback` dans les résultats), ou absente.
NATIVE, FALLBACK, NONE = "native", "fallback", "none"


@dataclass
class SearchResult:
    engine: str
    mode: str
    hits: List[Dict[str, Any]]
    total: int
    took_ms: float           # mesuré côté client, aller-retour HTTP compris
    fallback: bool = False   # True si une étape a été faite par l'application
    extra: Dict[str, Any] = field(default_factory=dict)
    # Étapes de debug (debug=True) : {label, final, request, query, took_ms, total, hits},
    # même forme que les debug_steps du prototype ES.
    debug: Optional[List[Dict[str, Any]]] = None


# Fenêtre de rerank : nombre de documents de la 1re étape soumis au cross-encoder.
# Plafond = limite --max-client-batch-size de tei-rerank (un seul appel /rerank).
RERANK_WINDOW_LIMIT = 100


def resolve_window(window: Optional[int], size: int) -> Optional[int]:
    """Fenêtre demandée (None = formule par défaut rerank_window(size)), contrôlée."""
    if window is None:
        return None
    if not size <= window <= RERANK_WINDOW_LIMIT:
        raise ValueError(f"fenêtre de rerank {window} hors bornes : de {size} (résultats) à {RERANK_WINDOW_LIMIT}")
    return window


def debug_hits(hits: List[Dict[str, Any]], limit: int = 10) -> List[Dict[str, Any]]:
    return [{"id": h["id"], "title": h.get("title"), "score": h.get("score")} for h in hits[:limit]]


def make_hit(doc_id: str, src: Dict[str, Any], score: Optional[float],
             snippet: Optional[str] = None) -> Dict[str, Any]:
    """Hit normalisé : mêmes clés que BaseSemanticSearch._format_hits du prototype."""
    author = src.get("author")
    if isinstance(author, str):
        author = [author]
    return {
        "id": doc_id,
        "title": src.get("title"),
        "url": src.get("url"),
        "snippet": snippet if snippet is not None else (src.get("meta_description") or ""),
        "score": float(score) if score is not None else 0.0,
        "publication_date": src.get("publication_date"),
        "author": author,
    }


class SearchBackend(ABC):
    name: str = ""

    @abstractmethod
    def capabilities(self) -> Dict[str, str]:
        """Brique → NATIVE / FALLBACK / NONE (matrice §3 de la spec)."""

    @abstractmethod
    def setup(self, lang: str) -> None:
        """Schéma/mapping, enregistrement des modèles, pipelines (idempotent)."""

    @abstractmethod
    def ingest(self, docs: Iterable[Dict[str, Any]], index: str, batch_size: int = 20) -> int:
        """Indexe les documents (le moteur calcule les embeddings) ; renvoie le nombre indexé."""

    @abstractmethod
    def _search(self, mode: str, query: str, lang: str, index: str, size: int,
                filters: Optional[Dict[str, Any]], window: Optional[int], debug: bool,
                rerank_input: str) -> SearchResult:
        ...

    def search(self, mode: str, query: str, lang: str, index: str, size: int = 10,
               filters: Optional[Dict[str, Any]] = None, window: Optional[int] = None,
               debug: bool = False, rerank_input: str = "title_meta", passages: bool = False) -> SearchResult:
        """`filters` : {author: [..], section: [..], years: [..]} (présélection, appliquée avant
        la recherche vectorielle) ; `window` : documents soumis au rerank (modes *_rerank) ;
        `rerank_input` : texte reranké, `title_meta` | `firstp` | `maxp` (spec §4.8) ;
        `passages` : passage sémantique de chaque hit des SEMANTIC_MODES (spec §4.9), hors `took_ms`."""
        if mode not in MODES:
            raise ValueError(f"mode inconnu : {mode!r} (attendus : {', '.join(MODES)})")
        if rerank_input not in RERANK_INPUTS:
            raise ValueError(f"texte reranké inconnu : {rerank_input!r} (attendus : {', '.join(RERANK_INPUTS)})")
        window = resolve_window(window, size) if mode.endswith("_rerank") else None
        t0 = time.perf_counter()
        result = self._search(mode, query, lang, index, size, filters or None, window, debug, rerank_input)
        result.took_ms = (time.perf_counter() - t0) * 1000
        if passages and mode in SEMANTIC_MODES and result.hits:
            self._attach_passages(query, lang, index, result, debug)
        return result

    def _best_chunks(self, query: str, lang: str, index: str, result: SearchResult) -> Dict[str, Dict[str, Any]]:
        """Meilleur chunk de chaque hit, natif au moteur : {id: {text, score, indicative}}."""
        return {}

    def _attach_passages(self, query: str, lang: str, index: str, result: SearchResult, debug: bool) -> None:
        """Étape 1 : meilleur chunk (moteur) ; étape 2 : phrase la plus proche (TEI, application)."""
        t0 = time.perf_counter()
        best = self._best_chunks(query, lang, index, result)
        ids = [h["id"] for h in result.hits if best.get(h["id"], {}).get("text")]
        url = os.environ.get("TEI_EMBED_URL", "http://host.docker.internal:8090").rstrip("/")
        near = dict(zip(ids, nearest_sentences(query, [best[i]["text"] for i in ids], lambda texts: embed(url, texts))))
        for h in result.hits:
            if h["id"] in near:
                b, n = best[h["id"]], near[h["id"]]
                h["semantic_passage"] = {"sentences": n["sentences"], "best": n["best"], "similarity": n["similarity"],
                                         "chunk_score": b.get("score"), "indicative": bool(b.get("indicative"))}
        ms = round((time.perf_counter() - t0) * 1000)
        result.extra["passages_ms"] = ms
        if debug and result.debug is not None:
            result.debug.append({"label": "Passages sémantiques : meilleur chunk (moteur), puis phrase la plus "
                                          f"proche (TEI, application) — {len(ids)}/{len(result.hits)} documents",
                                 "final": False, "request": result.extra.get("passages_request", "—"),
                                 "query": result.extra.get("passages_query"), "took_ms": ms,
                                 "total": len(ids), "hits": []})

    @abstractmethod
    def fetch(self, ids: List[str], index: str) -> Dict[str, Dict[str, Any]]:
        """Documents complets (title, url, body) par id, pour le RAG."""

    @abstractmethod
    def facets(self, index: str) -> Dict[str, List[Dict[str, Any]]]:
        """Valeurs de présélection de tout l'index : {author, section: [{key, doc_count}],
        years: [{year, doc_count}]}."""

    def ids(self, index: str, batch: int = 5000) -> Set[str]:
        """Identifiants de tous les documents de l'index (scroll trié `_doc`, API commune à
        ES et OpenSearch ; les chunks imbriqués des champs sémantiques ne sont pas des hits)."""
        resp = self.http.request("POST", f"/{index}/_search?scroll=2m",
                                 {"size": batch, "sort": ["_doc"], "_source": False})
        out: Set[str] = set()
        sid = resp.get("_scroll_id")
        try:
            while resp["hits"]["hits"]:
                out.update(h["_id"] for h in resp["hits"]["hits"])
                resp = self.http.request("POST", "/_search/scroll", {"scroll": "2m", "scroll_id": sid})
                sid = resp.get("_scroll_id", sid)
        finally:
            if sid:
                self.http.request("DELETE", "/_search/scroll", {"scroll_id": sid})
        return out

    def backfill_firstp(self, index: str, batch_size: int = 500) -> int:
        """Ajoute `rerank_firstp` aux documents existants (API commune à ES et OpenSearch).

        Mises à jour partielles `_bulk` `update` du seul champ : sans le champ sémantique,
        Elasticsearch réutilise les embeddings ; `_update_by_query` relancerait l'inférence.
        """
        import json

        mapping = self.http.request("GET", f"/{index}/_mapping/field/rerank_text")
        field = mapping[index]["mappings"]["rerank_text"]["mapping"]["rerank_text"]
        self.http.request("PUT", f"/{index}/_mapping", {"properties": {"rerank_firstp": {
            "type": "text", "analyzer": field.get("analyzer", "standard")}}})
        resp = self.http.request("POST", f"/{index}/_search?scroll=5m",
                                 {"size": batch_size, "sort": ["_doc"], "_source": ["title", "body"]})
        sid, count = resp.get("_scroll_id"), 0
        try:
            while resp["hits"]["hits"]:
                lines = []
                for h in resp["hits"]["hits"]:
                    src = h.get("_source", {})
                    lines.append(json.dumps({"update": {"_id": h["_id"]}}))
                    lines.append(json.dumps({"doc": {"rerank_firstp": firstp_text(src.get("title"), src.get("body"))}},
                                            ensure_ascii=False))
                out = self.http.request("POST", f"/{index}/_bulk", ndjson="\n".join(lines) + "\n")
                if out.get("errors"):
                    errs = [i["update"]["error"] for i in out["items"] if "error" in i["update"]]
                    raise RuntimeError(f"_bulk update : {len(errs)} erreur(s), 1re : {errs[0]}")
                count += len(resp["hits"]["hits"])
                print(f"  {count} documents complétés", flush=True)
                resp = self.http.request("POST", "/_search/scroll", {"scroll": "5m", "scroll_id": sid})
                sid = resp.get("_scroll_id", sid)
        finally:
            if sid:
                self.http.request("DELETE", "/_search/scroll", {"scroll_id": sid})
        self.http.request("POST", f"/{index}/_refresh")
        return count

    def indices(self, pattern: str) -> List[str]:
        """Index ouverts dont le nom correspond à `pattern` (API `_cat` commune à ES et OpenSearch)."""
        rows = self.http.request("GET", f"/_cat/indices/{pattern}?format=json&h=index&expand_wildcards=open")
        return sorted(r["index"] for r in rows or [])


FACET_SIZE = 50  # valeurs proposées par liste de présélection (comme la page ES)
# shard_size élevé : OpenSearch 3.10 rend des comptes `terms` approximatifs même sur un
# seul shard avec le shard_size par défaut (1,5 × size + 10) ; exact à 1000 (écarts §19).
FACET_SHARD_SIZE = 1000


def agg_facets(http, index: str) -> Dict[str, List[Dict[str, Any]]]:
    """Présélection de tout l'index par agrégations (API commune à ES et OpenSearch)."""
    body = {"size": 0, "aggs": {
        "author": {"terms": {"field": "author.keyword", "size": FACET_SIZE, "shard_size": FACET_SHARD_SIZE}},
        "section": {"terms": {"field": "url_path_dir1.keyword", "size": FACET_SIZE,
                              "shard_size": FACET_SHARD_SIZE}},
        "years": {"date_histogram": {"field": "publication_date", "calendar_interval": "year",
                                     "format": "yyyy", "min_doc_count": 1}},
    }}
    aggs = http.request("POST", f"/{index}/_search", body)["aggregations"]
    terms = lambda n: [{"key": b["key"], "doc_count": b["doc_count"]} for b in aggs[n]["buckets"]]
    return {"author": terms("author"), "section": terms("section"),
            "years": [{"year": int(b["key_as_string"]), "doc_count": b["doc_count"]}
                      for b in aggs["years"]["buckets"]]}


def bulk_index(http, docs: Iterable[Dict[str, Any]], index: str, batch_size: int,
               pipeline: Optional[str] = None) -> int:
    """_bulk commun à ES et OpenSearch (même API). L'_id est l'`id` du document crawler."""
    import json

    count, lines = 0, []

    def flush():
        nonlocal lines
        if not lines:
            return
        path = f"/{index}/_bulk" + (f"?pipeline={pipeline}" if pipeline else "")
        resp = http.request("POST", path, ndjson="\n".join(lines) + "\n")
        if resp.get("errors"):
            errs = [i["index"]["error"] for i in resp["items"] if "error" in i["index"]]
            raise RuntimeError(f"_bulk : {len(errs)} erreur(s), 1re : {errs[0]}")
        lines = []

    for doc in docs:
        lines.append(json.dumps({"index": {"_id": doc.get("id")}}))
        lines.append(json.dumps(doc, ensure_ascii=False))
        count += 1
        if count % batch_size == 0:
            flush()
            print(f"  {count} documents indexés", flush=True)
    flush()
    http.request("POST", f"/{index}/_refresh")
    return count
