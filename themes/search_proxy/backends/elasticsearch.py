"""Adaptateur Elasticsearch : réutilise tel quel le prototype themes/semantic_search.

Les requêtes de chaque mode sont celles des retrievers du prototype
(NlpSemanticSearchFactory) : aucune duplication de DSL. Le schéma, les
pipelines et les endpoints d'inférence restent gérés par les cibles make
existantes (crawl-setup-semantic, crawl-setup-rerank, crawl-setup-bge-m3).
"""
import os
from typing import Any, Dict, Iterable, List, Optional

from elasticsearch import Elasticsearch

from themes.semantic_search.modules.nlp_semantic_search import NlpSemanticSearchFactory

from ..httpclient import JsonHttp
from .base import NATIVE, SearchBackend, SearchResult, agg_facets, bulk_index
from .rerank_input import firstp_text


class ElasticsearchBackend(SearchBackend):
    name = "es"

    def __init__(self):
        url = os.environ.get("ES_URL", "http://host.docker.internal:9200")
        user = os.environ.get("ES_USER", "elastic")
        password = os.environ.get("ES_PASSWORD", "changeme")
        self.es = Elasticsearch(url, basic_auth=(user, password), verify_certs=False, request_timeout=120)
        self.http = JsonHttp(url, user, password)

    def capabilities(self) -> Dict[str, str]:
        return {"embedding": NATIVE, "chunking": NATIVE, "query_embedding": NATIVE,
                "hybrid_rrf": NATIVE, "rerank": NATIVE, "rerank_maxp": NATIVE, "semantic_passage": NATIVE}

    def setup(self, lang: str) -> None:
        print("Elasticsearch : schéma et modèles gérés par les cibles existantes —\n"
              "  make crawl-setup-semantic && make crawl-setup-rerank && make crawl-setup-bge-m3")

    def ingest(self, docs: Iterable[Dict[str, Any]], index: str, batch_size: int = 20) -> int:
        # Le template crawl-semantic-m3-{lang}-* applique default_pipeline=rerank-text ;
        # rerank_firstp (FirstP) est calculé ici, par la même fonction que partout (§4.8).
        docs = (dict(d, rerank_firstp=firstp_text(d.get("title"), d.get("body"))) for d in docs)
        return bulk_index(self.http, docs, index, batch_size)

    def _search(self, mode: str, query: str, lang: str, index: str, size: int,
                filters: Optional[Dict[str, Any]], window: Optional[int], debug: bool,
                rerank_input: str) -> SearchResult:
        # Filtres : clauses `filter` des retrievers du prototype ; autour de la requête
        # `semantic`, l'ES les applique en pré-filtre du kNN (cf. écarts, filtres).
        retriever = NlpSemanticSearchFactory.build(mode, es_client=self.es)
        kwargs = {"window": window, "rerank_input": rerank_input} if mode.endswith("_rerank") else {}
        hits, total = retriever.search(query=query, lang=lang, size=size, index=index,
                                       filters=filters, debug=debug, **kwargs)
        # 1er fragment du surligneur `semantic` (chunks triés par score) : le chunk qui a
        # motivé le match, gardé pour les passages sémantiques (spec §4.9).
        chunks = {h["id"]: (h.get("semantic_snippets") or [None])[0] for h in hits}
        for h in hits:  # champs internes du prototype, hors format commun
            for k in ("semantic_snippets", "rerank_score", "_rerank_text"):
                h.pop(k, None)
        steps = None
        if debug:  # même forme que les autres adaptateurs : took_ms au lieu de es_took_ms
            steps = [dict({k: v for k, v in st.items() if k != "es_took_ms"}, took_ms=st.get("es_took_ms"))
                     for st in retriever.debug_steps or []]
        return SearchResult(self.name, mode, hits, total, 0.0, debug=steps, extra={"semantic_chunks": chunks})

    def _best_chunks(self, query: str, lang: str, index: str, result: SearchResult) -> Dict[str, Dict[str, Any]]:
        """Surligneur `semantic` de la requête principale : aucune requête de plus."""
        result.extra["passages_request"] = "surligneur semantic de la requête principale (body_semantic)"
        return {i: {"text": t, "score": None} for i, t in result.extra.get("semantic_chunks", {}).items() if t}

    def fetch(self, ids: List[str], index: str) -> Dict[str, Dict[str, Any]]:
        resp = self.http.request("POST", f"/{index}/_mget?_source=title,url,body", {"ids": ids})
        return {d["_id"]: d["_source"] for d in resp["docs"] if d.get("found")}

    def facets(self, index: str) -> Dict[str, List[Dict[str, Any]]]:
        return agg_facets(self.http, index)
