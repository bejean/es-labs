"""Adaptateur OpenSearch 3.x, en natif (cf. spec §3 et résultats du POC §5.1).

- Embedding : modèle distant ml-commons → TEI bge-m3 (opensearch/connectors/).
- Champ `semantic` avec découpage natif, alimenté depuis `body` par le
  pipeline d'ingestion (équivalent du copy_to de l'ES).
- Hybride : requête `hybrid` + search pipeline RRF (`score-ranker-processor`).
- Rerank : processeur de réponse `rerank` → TEI bge-reranker-v2-m3, sur le
  champ `rerank_text` (même champ que l'ES, calculé par le même script), ou sur
  `rerank_firstp` (FirstP). MaxP n'a pas d'équivalent natif : fallback
  applicatif (`rerank_input.best_passage`, spec §4.8).

Le mapping est dérivé des composants ES (elasticsearch/components/) pour que
les champs lexicaux et leurs analyseurs soient identiques dans les deux moteurs.
"""
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from themes.semantic_search.modules.nlp_semantic_search.base_semantic_search import BaseSemanticSearch
from themes.semantic_search.modules.nlp_semantic_search.bm25 import build_bm25_query
from themes.semantic_search.modules.nlp_semantic_search.bm25_rerank import rerank_window
from themes.semantic_search.modules.nlp_semantic_search.hybrid import RRF_RANK_CONSTANT, RRF_RANK_WINDOW

from ..httpclient import HttpError, JsonHttp
from .base import FALLBACK, NATIVE, SearchBackend, SearchResult, agg_facets, bulk_index, debug_hits, make_hit
from .rerank_input import firstp_text, rerank_text_for, tei_rerank

ROOT = Path(__file__).resolve().parents[3]
EMBED_MODEL = "bge-m3"
RERANK_MODEL = "bge-reranker-v2-m3"
INGEST_PIPELINE = "search-proxy-ingest"
PIPE_HYBRID = "search-proxy-hybrid"
PIPE_RERANK = "search-proxy-rerank"
PIPE_HYBRID_RERANK = "search-proxy-hybrid-rerank"
PIPE_RERANK_FIRSTP = "search-proxy-rerank-firstp"
PIPE_HYBRID_RERANK_FIRSTP = "search-proxy-hybrid-rerank-firstp"
# Découpage le plus proche de l'ES (stratégie `sentence`, 250 mots, 1 phrase de
# recouvrement) : OpenSearch n'a pas de découpage par phrase ; fixed_token_length
# compte des tokens du tokenizer standard (≈ mots).
CHUNKING = [{"algorithm": "fixed_token_length", "parameters": {"token_limit": 250, "overlap_rate": 0.1}}]


def template_name(lang: str) -> str:
    return f"crawl-semantic-m3-{lang}"


class OpenSearchBackend(SearchBackend):
    name = "os"

    def __init__(self):
        self.http = JsonHttp(os.environ.get("OPENSEARCH_URL", "http://host.docker.internal:9201"))
        # Nom sous lequel OpenSearch joint TEI (labs-net : infer-host via dns-infer).
        self.infer_host = os.environ.get("INFER_HOST", "infer-host")
        # TEI vu depuis l'application (fallback MaxP).
        self.tei_rerank = os.environ.get("TEI_RERANK_URL", "http://host.docker.internal:8091").rstrip("/")

    def capabilities(self) -> Dict[str, str]:
        return {"embedding": NATIVE, "chunking": NATIVE, "query_embedding": NATIVE,
                "hybrid_rrf": NATIVE, "rerank": NATIVE, "rerank_maxp": FALLBACK, "semantic_passage": NATIVE}

    def _best_chunks(self, query: str, lang: str, index: str, result: SearchResult) -> Dict[str, Dict[str, Any]]:
        """Chunk qui a donné le score sémantique : `nested` sur les chunks du champ `semantic`,
        `score_mode: max`, `inner_hits` de taille 1 (spec §4.9). Le filtre des `_id` est dans la
        requête `neural` (filtrage efficace) : hors du `nested`, le kNN global en perdrait."""
        ids = [h["id"] for h in result.hits]
        path = "body_semantic_semantic_info.chunks"
        if not hasattr(self, "_embed_model"):
            self._embed_model = self._model_id(EMBED_MODEL)
        body = {"size": len(ids), "_source": False, "query": {"nested": {
            "path": path, "score_mode": "max",
            "query": {"neural": {f"{path}.embedding": {"query_text": query, "model_id": self._embed_model,
                                                     "k": len(ids), "filter": {"ids": {"values": ids}}}}},
            "inner_hits": {"size": 1, "_source": [f"{path}.text"]}}}}
        result.extra["passages_request"] = f"POST /{index}/_search"
        result.extra["passages_query"] = body
        resp = self.http.request("POST", f"/{index}/_search", body)
        out: Dict[str, Dict[str, Any]] = {}
        for h in resp["hits"]["hits"]:
            inner = h.get("inner_hits", {}).get(path, {}).get("hits", {}).get("hits", [])
            if inner:
                out[h["_id"]] = {"text": inner[0].get("_source", {}).get("text"), "score": inner[0].get("_score")}
        return out

    # ---------- setup ----------

    def _model_id(self, name: str) -> Optional[str]:
        resp = self.http.request("POST", "/_plugins/_ml/models/_search", {
            "query": {"bool": {"must": [{"term": {"name.keyword": name}}],
                               "must_not": [{"exists": {"field": "chunk_number"}}]}},
            "size": 10})
        for h in resp.get("hits", {}).get("hits", []):
            if h["_source"].get("model_state") == "DEPLOYED":
                return h["_id"]
        return None

    def _ensure_model(self, name: str, connector_file: str, model_config: Optional[dict] = None) -> str:
        model_id = self._model_id(name)
        if model_id:
            print(f"  modèle {name} déjà déployé : {model_id}")
            return model_id
        text = (ROOT / "opensearch" / "connectors" / connector_file).read_text()
        connector = json.loads(text.replace("infer-host", self.infer_host))
        cid = self.http.request("POST", "/_plugins/_ml/connectors/_create", connector)["connector_id"]
        body = {"name": name, "function_name": "remote", "connector_id": cid}
        if model_config:
            body["model_config"] = model_config
        model_id = self.http.request("POST", "/_plugins/_ml/models/_register?deploy=true", body)["model_id"]
        for _ in range(30):  # le déploiement est asynchrone
            if self.http.request("GET", f"/_plugins/_ml/models/{model_id}").get("model_state") == "DEPLOYED":
                break
            time.sleep(1)
        else:
            raise RuntimeError(f"modèle {name} ({model_id}) non déployé après 30 s")
        print(f"  modèle {name} créé : {model_id}")
        return model_id

    def setup(self, lang: str) -> None:
        print("OpenSearch : réglages ml-commons")
        self.http.request("PUT", "/_cluster/settings", {"persistent": {
            "plugins.ml_commons.only_run_on_ml_node": False,
            "plugins.ml_commons.connector.private_ip_enabled": True,
            "plugins.ml_commons.trusted_connector_endpoints_regex":
                [f"^http://{self.infer_host.replace('.', chr(92) + '.')}:809[01]/.*$"]}})

        print("OpenSearch : modèles distants (TEI)")
        emb = self._ensure_model(EMBED_MODEL, "bge-m3-embedding.json", {
            "model_type": "text_embedding", "embedding_dimension": 1024,
            "framework_type": "sentence_transformers", "additional_config": {"space_type": "cosinesimil"}})
        rr = self._ensure_model(RERANK_MODEL, "bge-reranker-v2-m3.json")

        print("OpenSearch : pipeline d'ingestion (rerank_text + body → body_semantic)")
        es_pipeline = json.loads((ROOT / "elasticsearch/pipelines/rerank-text.json").read_text())
        es_pipeline["processors"].append({"script": {
            "description": "Alimente le champ semantic depuis body (équivalent du copy_to ES)",
            "lang": "painless",
            "source": "if (ctx.containsKey('body') && ctx.body != null) { ctx.body_semantic = ctx.body; }"}})
        self.http.request("PUT", f"/_ingest/pipeline/{INGEST_PIPELINE}", es_pipeline)

        print(f"OpenSearch : index template {template_name(lang)}-*")
        base = json.loads((ROOT / f"elasticsearch/components/crawler-mappings-{lang}.json").read_text())
        props = base["template"]["mappings"]["properties"]
        analyzer = "french" if lang == "fr" else "english"
        props["rerank_text"] = {"type": "text", "analyzer": analyzer}
        props["rerank_firstp"] = {"type": "text", "analyzer": analyzer}
        props["body_semantic"] = {"type": "semantic", "model_id": emb, "chunking": CHUNKING}
        self.http.request("PUT", f"/_index_template/{template_name(lang)}", {
            "index_patterns": [f"{template_name(lang)}-*"],
            "priority": 200,
            "template": {
                "settings": {"index": {"knn": True, "number_of_shards": 1, "number_of_replicas": 0,
                                       "default_pipeline": INGEST_PIPELINE}},
                "mappings": {"properties": props},
            }})

        print("OpenSearch : search pipelines (RRF, rerank et RRF + rerank, sur rerank_text et rerank_firstp)")
        rrf = {"score-ranker-processor": {"combination": {"technique": "rrf", "rank_constant": RRF_RANK_CONSTANT}}}
        self.http.request("PUT", f"/_search/pipeline/{PIPE_HYBRID}", {"phase_results_processors": [rrf]})
        for fld, pipe, hybrid_pipe in (("rerank_text", PIPE_RERANK, PIPE_HYBRID_RERANK),
                                       ("rerank_firstp", PIPE_RERANK_FIRSTP, PIPE_HYBRID_RERANK_FIRSTP)):
            rerank = {"rerank": {"ml_opensearch": {"model_id": rr}, "context": {"document_fields": [fld]}}}
            self.http.request("PUT", f"/_search/pipeline/{pipe}", {"response_processors": [rerank]})
            self.http.request("PUT", f"/_search/pipeline/{hybrid_pipe}",
                              {"phase_results_processors": [rrf], "response_processors": [rerank]})

    # ---------- ingest / fetch ----------

    def ingest(self, docs: Iterable[Dict[str, Any]], index: str, batch_size: int = 20) -> int:
        # Créé explicitement (via le template) : la création implicite par _bulk
        # échoue avec un champ `semantic` (« Failed to find model », OpenSearch 3.10).
        try:
            self.http.request("PUT", f"/{index}")
        except HttpError as exc:
            if "resource_already_exists_exception" not in exc.body:
                raise
        docs = (dict(d, rerank_firstp=firstp_text(d.get("title"), d.get("body"))) for d in docs)
        return bulk_index(self.http, docs, index, batch_size)

    def fetch(self, ids: List[str], index: str) -> Dict[str, Dict[str, Any]]:
        resp = self.http.request("POST", f"/{index}/_mget?_source=title,url,body", {"ids": ids})
        return {d["_id"]: d["_source"] for d in resp["docs"] if d.get("found")}

    def facets(self, index: str) -> Dict[str, List[Dict[str, Any]]]:
        return agg_facets(self.http, index)

    # ---------- search ----------

    def _search(self, mode: str, query: str, lang: str, index: str, size: int,
                filters: Optional[Dict[str, Any]], window: Optional[int], debug: bool,
                rerank_input: str) -> SearchResult:
        # Mêmes clauses de filtre que le prototype ES : `filter` du bool lexical, et
        # `filter` de la requête neural, appliqué par faiss pendant la recherche kNN
        # (pré-filtre) plutôt qu'après.
        clauses = BaseSemanticSearch._build_filters(filters)
        bm25 = build_bm25_query(query, clauses)  # même requête lexicale que le prototype ES

        def neural(k: int) -> Dict[str, Any]:
            n: Dict[str, Any] = {"query_text": query, "k": k}
            if clauses:
                n["filter"] = {"bool": {"filter": clauses}}
            return {"neural": {"body_semantic": n}}

        rrf_window = max(RRF_RANK_WINDOW, size)
        rr_window = window or rerank_window(size)
        pipeline, rerank = None, mode.endswith("_rerank")
        # Rerank natif sur rerank_text ou rerank_firstp ; MaxP : 1re étape seule, puis fallback.
        app_rerank = rerank and rerank_input == "maxp"
        pipe_rr, pipe_hrr = ((PIPE_RERANK_FIRSTP, PIPE_HYBRID_RERANK_FIRSTP) if rerank_input == "firstp"
                             else (PIPE_RERANK, PIPE_HYBRID_RERANK))
        if app_rerank:
            pipe_rr, pipe_hrr = None, PIPE_HYBRID
        if mode == "bm25":
            q, fetch = bm25, size
        elif mode == "semantic":
            q, fetch = neural(size), size
        elif mode == "semantic_rerank":
            q, fetch, pipeline = neural(rr_window), rr_window, pipe_rr
        elif mode in ("hybrid", "hybrid_rerank"):
            hwin = max(rrf_window, rr_window) if rerank else rrf_window
            q = {"hybrid": {"pagination_depth": hwin, "queries": [bm25, neural(hwin)]}}
            pipeline = pipe_hrr if rerank else PIPE_HYBRID
            fetch = rr_window if rerank else size
        else:  # bm25_rerank
            q, fetch, pipeline = bm25, rr_window, pipe_rr
        # Le processeur rerank reclasse les hits renvoyés : on en demande `rr_window`
        # (même fenêtre que text_similarity_reranker côté ES) puis on tronque à `size`.
        body: Dict[str, Any] = {"size": fetch, "query": q,
                                "_source": {"excludes": ["body_semantic", "body_semantic_semantic_info"]}}
        if rerank and not app_rerank:
            body["ext"] = {"rerank": {"query_context": {"query_text": query}}}
        path = f"/{index}/_search" + (f"?search_pipeline={pipeline}" if pipeline else "")
        resp = self.http.request("POST", path, body)
        raw = resp["hits"]["hits"]
        total = resp["hits"]["total"]
        total = int(total["value"] if isinstance(total, dict) else total)
        steps = []
        if debug:
            label = {"bm25": "BM25", "semantic": "neural (kNN faiss)", "hybrid": "hybrid + pipeline RRF"}
            first = label[mode.replace("_rerank", "")]
            if rerank and not app_rerank:
                first += f" → rerank TEI sur {rerank_input} (pipeline {pipeline}, {fetch} documents)"
            elif app_rerank:
                first += f" ({fetch} documents) — 1re étape, rerank applicatif MaxP ensuite"
            elif pipeline:
                first += f" (pipeline {pipeline})"
            steps.append({"label": first, "final": not app_rerank, "request": f"POST {path}", "query": body,
                          "took_ms": resp.get("took"), "total": total,
                          "hits": debug_hits([make_hit(h["_id"], h.get("_source", {}), h.get("_score"))
                                              for h in raw])})
        if app_rerank:  # MaxP : meilleur passage choisi par l'application, puis TEI /rerank
            t0 = time.perf_counter()
            docs = [dict(h.get("_source", {}), _id=h["_id"], score=h.get("_score")) for h in raw]
            docs = tei_rerank(self.tei_rerank, query, docs, [rerank_text_for("maxp", query, d) for d in docs])
            hits = [make_hit(d["_id"], d, d.get("score")) for d in docs[:size]]
            if debug:
                steps.append({"label": f"Rerank applicatif : TEI /rerank sur maxp ({len(docs)} documents)",
                              "final": True, "request": f"POST {self.tei_rerank}/rerank",
                              "query": {"query": query, "texts": f"<meilleur passage des {len(docs)} documents>"},
                              "took_ms": round((time.perf_counter() - t0) * 1000), "total": len(docs),
                              "hits": debug_hits(hits)})
        else:
            hits = [make_hit(h["_id"], h.get("_source", {}), h.get("_score")) for h in raw[:size]]
        return SearchResult(self.name, mode, hits, total, 0.0, fallback=app_rerank,
                            debug=steps if debug else None)
