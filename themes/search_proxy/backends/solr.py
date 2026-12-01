"""Adaptateur Solr 10.1 (cf. spec §3 et résultats du POC §5.1).

Un core par index, créé depuis le configset `solr/configsets/search-proxy`
(propriété `search.proxy.lang` → analyseur text_fr / text_en, alignés sur
l'analyseur french / english des mappings ES).

Deux variantes interrogent le même core :

- `solr` (natif) : la chaîne `textToVector` (module language-models, TEI
  bge-m3) vectorise `body` → `body_vector`, **un vecteur par document** :
  Solr n'a pas de découpage natif.
- `solr-chunks` (fallback déclaré) : l'application découpe `body` comme l'ES
  (phrases, 250 mots, 1 phrase de recouvrement), vectorise les chunks via TEI
  et les indexe en documents enfants ; la requête reste native
  (`knn_text_to_vector` + `childrenOf`, score du meilleur chunk).

Commun aux deux : BM25 équivalent du `multi_match best_fields` du prototype
(disjonction d'un `edismax` par champ, mêmes champs et poids),
hybride RRF natif (`/hybrid`, CombinedQuerySearchHandler). Le rerank
cross-encoder n'existe pas dans Solr : fallback applicatif, appel direct de
TEI `/rerank` sur `rerank_text` (même champ, même calcul que l'ES), ou sur le
texte FirstP / MaxP calculé depuis `body` à la requête (spec §4.8).
"""
import fnmatch
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from themes.semantic_search.modules.nlp_semantic_search.bm25_rerank import rerank_window
from themes.semantic_search.modules.nlp_semantic_search.hybrid import RRF_RANK_CONSTANT, RRF_RANK_WINDOW

from ..httpclient import JsonHttp
from .base import FACET_SIZE, FALLBACK, NATIVE, NONE, SearchBackend, SearchResult, debug_hits, make_hit
from .rerank_input import chunk_text, rerank_text_for, tei_rerank

ROOT = Path(__file__).resolve().parents[3]
CONFIGSET = "search-proxy"
MODEL = "bge-m3"
# Mêmes champs et poids que build_bm25_query. `best_fields` est centré sur les
# champs (chaque champ score tous les termes, on garde le meilleur champ) alors
# qu'un edismax multi-champs est centré sur les termes : on reproduit donc
# best_fields par une disjonction (maxscore, tie 0) d'un edismax par champ. La
# requête utilisateur passe par le paramètre sp_q, jamais dans la chaîne.
BM25_FIELDS = (("title", 3), ("meta_description", 2), ("headings", 2), ("body", 1))
BEST_FIELDS = {"maxscore": {"tie": 0, "query": " ".join(
    f'_query_:"{{!edismax qf={f}^{b} v=$sp_q}}"' for f, b in BM25_FIELDS)}}
PARENTS = "*:* -_nest_path_:*"
FL = "id,title,url,meta_description,publication_date,author,score"
# File de candidats kNN : Solr parcourt chaque graphe HNSW avec une file de
# `topK`. L'ES, pour le même `k`, en examine 3 × k (num_candidates porté à
# k × oversample par le rescoring bbq_hnsw, oversample 3 par défaut). On demande
# donc topK = 3 × k et on ne garde que les k premiers (cf. écarts §7).
KNN_CANDIDATES_FACTOR = 3
EMBED_BATCH = 16
# Champs envoyés à Solr (la chaîne textToVector ne crée pas de champs inconnus).
FIELDS = ("id", "title", "url", "url_host", "url_path_dir1", "body", "meta_description", "headings",
          "author", "publication_date")


def lang_of(index: str) -> str:
    """Langue tirée du nom d'index (convention crawl-semantic-m3-{lang}-*, comme le template OpenSearch)."""
    m = re.search(r"(?:^|-)(en|fr)(?:-|$)", index)
    if not m:
        raise ValueError(f"langue introuvable dans le nom d'index {index!r} (attendu : …-fr-… ou …-en-…)")
    return m.group(1)


def _quote(v: str) -> str:
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def filter_queries(filters: Optional[Dict[str, Any]]) -> List[str]:
    """Présélection → fq Solr (mêmes sémantiques que les clauses `filter` de l'ES :
    OU entre les valeurs d'une liste, ET entre les listes)."""
    if not filters:
        return []
    fqs = []
    for key, field in (("author", "author"), ("section", "url_path_dir1")):
        if filters.get(key):
            fqs.append(f"{field}:(" + " OR ".join(_quote(v) for v in filters[key]) + ")")
    if filters.get("years"):
        fqs.append("publication_date:(" + " OR ".join(
            f"[{y}-01-01T00:00:00Z TO {int(y) + 1}-01-01T00:00:00Z}}" for y in filters["years"]) + ")")
    return fqs


def _post_json(url: str, body: Any, timeout: float = 300) -> Any:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


class SolrBackend(SearchBackend):
    name = "solr"
    chunks = False

    def __init__(self):
        self.base = os.environ.get("SOLR_URL", "http://host.docker.internal:8983/solr").rstrip("/")
        self.http = JsonHttp(self.base, timeout=600)
        # Nom sous lequel Solr joint TEI (labs-net : infer-host via dns-infer).
        self.infer_host = os.environ.get("INFER_HOST", "infer-host")
        # TEI vu depuis l'application (fallbacks chunks et rerank).
        self.tei_embed = os.environ.get("TEI_EMBED_URL", "http://host.docker.internal:8090").rstrip("/")
        self.tei_rerank = os.environ.get("TEI_RERANK_URL", "http://host.docker.internal:8091").rstrip("/")
        self._ready: set = set()

    def capabilities(self) -> Dict[str, str]:
        return {"embedding": NATIVE, "chunking": NONE, "query_embedding": NATIVE,
                "hybrid_rrf": NATIVE, "rerank": FALLBACK, "rerank_maxp": FALLBACK, "semantic_passage": FALLBACK}

    def _best_chunks(self, query: str, lang: str, index: str, result: SearchResult) -> Dict[str, Dict[str, Any]]:
        """Meilleur chunk enfant de chaque hit (spec §4.9) : kNN sur `chunk_vector` limité aux
        enfants des hits affichés, `topK` = leur nombre, donc exact. Pour `solr-chunks`, c'est le
        chunk qui a donné le score (`childrenOf`, score max) ; pour `solr` (un vecteur par
        article), un passage indicatif, qui n'a pas servi au classement."""
        ids = [h["id"] for h in result.hits]
        params = {"sp_parents": PARENTS, "sp_pf": "id:(" + " OR ".join(_quote(i) for i in ids) + ")",
                  "sp_prefilter": "{!child of=$sp_parents v=$sp_pf}"}
        count = self.http.request("POST", f"/{index}/select?wt=json", {
            "query": "{!lucene v=$sp_prefilter}", "limit": 0, "params": params})["response"]["numFound"]
        if not count:
            return {}
        body = {"query": f"{{!knn_text_to_vector model={MODEL} f=chunk_vector topK={count} preFilter=$sp_prefilter}}"
                         + query, "limit": count, "fields": ["id", "chunk_text", "score"], "params": params}
        result.extra["passages_request"] = f"POST /{index}/select"
        result.extra["passages_query"] = body
        out: Dict[str, Dict[str, Any]] = {}
        for d in self.http.request("POST", f"/{index}/select?wt=json", body)["response"]["docs"]:
            parent = d["id"].rsplit("#c", 1)[0]
            if parent not in out:  # réponse triée par score : le 1er enfant est le meilleur
                out[parent] = {"text": d.get("chunk_text"), "score": d.get("score"), "indicative": not self.chunks}
        return out

    # ---------- setup ----------

    def setup(self, lang: str) -> None:
        print("Solr : rien à préparer globalement. Chaque index est un core créé à la 1re"
              f" ingestion depuis le configset {CONFIGSET} (langue tirée du nom d'index).")

    def _ensure_core(self, index: str) -> None:
        """Crée le core si besoin et (ré)enregistre le modèle.

        Le configset est monté en lecture seule et partagé : Solr garde alors le
        model store en mémoire (« switching to use InMemory storage ») ; il est
        perdu au redémarrage de Solr, d'où ce contrôle avant chaque usage.
        """
        if index in self._ready:
            return
        status = self.http.request("GET", f"/admin/cores?action=STATUS&core={index}&wt=json")
        if not status["status"].get(index):
            lang = lang_of(index)
            q = urllib.parse.urlencode({"action": "CREATE", "name": index, "configSet": CONFIGSET,
                                        "property.search.proxy.lang": lang, "wt": "json"})
            self.http.request("GET", f"/admin/cores?{q}")
            print(f"  core {index} créé (configset {CONFIGSET}, langue {lang})")
        store = self.http.request("GET", f"/{index}/schema/text-to-vector-model-store?wt=json")
        if not any(m["name"] == MODEL for m in store.get("models", [])):
            model = json.loads((ROOT / "solr/models/bge-m3.json").read_text().replace("infer-host", self.infer_host))
            self.http.request("PUT", f"/{index}/schema/text-to-vector-model-store", model)
            print(f"  modèle {MODEL} enregistré dans {index}")
        self._ready.add(index)

    # ---------- ingest / fetch ----------

    def _embed(self, texts: List[str]) -> List[List[float]]:
        out: List[List[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            resp = _post_json(f"{self.tei_embed}/v1/embeddings",
                              {"input": texts[i:i + EMBED_BATCH], "model": "BAAI/bge-m3"})
            out += [d["embedding"] for d in sorted(resp["data"], key=lambda d: d["index"])]
        return out

    def _to_solr(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        d = {k: doc[k] for k in FIELDS if doc.get(k) not in (None, "", [])}
        if "publication_date" in d:
            d["publication_date"] = f"{d['publication_date'][:10]}T00:00:00Z"
        # rerank_text : même calcul que le pipeline ES elasticsearch/pipelines/rerank-text.json.
        t, m = doc.get("title") or "", doc.get("meta_description") or ""
        d["rerank_text"] = t if not m else f"{t}. {m}"
        # Fallback chunks : découpés et vectorisés par l'application, indexés en enfants.
        texts = chunk_text(doc.get("body") or "")
        if texts:
            d["chunks"] = [{"id": f"{d['id']}#c{i}", "chunk_text": t, "chunk_vector": v}
                           for i, (t, v) in enumerate(zip(texts, self._embed(texts)))]
        return d

    def ingest(self, docs: Iterable[Dict[str, Any]], index: str, batch_size: int = 20) -> int:
        """Alimente les deux variantes : body_vector (natif) et chunks enfants (fallback).

        Un document est réindexé avec ses enfants : Solr remplace le bloc entier.
        """
        self._ensure_core(index)
        count, batch = 0, []

        def flush():
            if batch:
                self.http.request("POST", f"/{index}/update?update.chain=textToVector&wt=json", batch)
                batch.clear()

        for doc in docs:
            batch.append(self._to_solr(doc))
            count += 1
            if count % batch_size == 0:
                flush()
                print(f"  {count} documents indexés", flush=True)
        flush()
        self.http.request("GET", f"/{index}/update?commit=true&wt=json")
        return count

    def backfill_firstp(self, index: str, batch_size: int = 500) -> int:
        """Rien à remplir : le texte FirstP est calculé depuis `body` à la requête."""
        print(f"  {self.name} : rien à faire (FirstP calculé depuis body au moment du rerank)")
        return 0

    def fetch(self, ids: List[str], index: str) -> Dict[str, Dict[str, Any]]:
        q = urllib.parse.urlencode({"ids": ",".join(ids), "fl": "id,title,url,body", "wt": "json"})
        resp = self.http.request("GET", f"/{index}/get?{q}")
        return {d["id"]: d for d in resp["response"]["docs"]}

    def ids(self, index: str, batch: int = 5000) -> set:
        """Identifiants des documents parents (cursorMark trié par id) ; les chunks enfants
        de `solr-chunks` partagent le core et sont exclus."""
        self._ensure_core(index)
        out, cursor = set(), "*"
        while True:
            q = urllib.parse.urlencode({"q": "*:*", "fq": PARENTS, "fl": "id", "sort": "id asc",
                                        "rows": batch, "cursorMark": cursor, "wt": "json"})
            resp = self.http.request("GET", f"/{index}/select?{q}")
            out.update(d["id"] for d in resp["response"]["docs"])
            if resp["nextCursorMark"] == cursor:
                return out
            cursor = resp["nextCursorMark"]

    def indices(self, pattern: str) -> List[str]:
        """Cores existants dont le nom correspond à `pattern` (un core = un index)."""
        status = self.http.request("GET", "/admin/cores?action=STATUS&indexInfo=false&wt=json")
        return sorted(c for c in status["status"] if fnmatch.fnmatch(c, pattern))

    def facets(self, index: str) -> Dict[str, List[Dict[str, Any]]]:
        """JSON facets sur les documents parents (le core contient aussi les chunks enfants)."""
        self._ensure_core(index)
        body = {"query": "*:*", "filter": [PARENTS], "limit": 0, "facet": {
            "author": {"type": "terms", "field": "author", "limit": FACET_SIZE},
            "section": {"type": "terms", "field": "url_path_dir1", "limit": FACET_SIZE},
            "years": {"type": "range", "field": "publication_date", "start": "1970-01-01T00:00:00Z",
                      "end": "NOW/YEAR+1YEAR", "gap": "+1YEAR"},
        }}
        f = self.http.request("POST", f"/{index}/select?wt=json", body).get("facets", {})
        terms = lambda n: [{"key": b["val"], "doc_count": b["count"]} for b in f.get(n, {}).get("buckets", [])]
        return {"author": terms("author"), "section": terms("section"),
                "years": [{"year": int(str(b["val"])[:4]), "doc_count": b["count"]}
                          for b in f.get("years", {}).get("buckets", []) if b["count"]]}

    # ---------- search ----------

    def _vector_query(self, query: str, k: int, fqs: List[str]) -> Dict[str, Any]:
        """Requête vectorielle JSON DSL : vecteur du document, ou meilleur chunk enfant.

        Présélection : `preFilter` explicite du kNN (pré-filtre, y compris quand le kNN
        n'est pas la requête principale, comme dans l'hybride)."""
        if not self.chunks:
            knn = {"model": MODEL, "f": "body_vector", "topK": k * KNN_CANDIDATES_FACTOR, "query": query}
            if fqs:
                knn["preFilter"] = fqs
            return {"knn_text_to_vector": knn}
        return {"lucene": {"query": "{!parent which=$sp_parents score=max v=$sp_chunks}"}}

    def _chunk_params(self, query: str, k: int, fqs: List[str]) -> Dict[str, str]:
        if not self.chunks:
            return {}
        topk = k * KNN_CANDIDATES_FACTOR
        # Les filtres portent sur les champs du parent : on pré-filtre les chunks par
        # leurs parents retenus ({!child of=…}), sinon le kNN choisirait des chunks
        # d'articles exclus ensuite par le fq.
        pre = " preFilter=$sp_prefilter" if fqs else ""
        local = f"{{!knn_text_to_vector model={MODEL} f=chunk_vector topK={topk} childrenOf=$sp_parents{pre}}}"
        params = {"sp_parents": PARENTS, "sp_chunks": local + query}
        if fqs:
            params["sp_prefilter"] = "{!child of=$sp_parents v=$sp_pf}"
            params["sp_pf"] = " AND ".join(f"({fq})" for fq in fqs)
        return params

    def _rerank(self, query: str, docs: List[Dict[str, Any]], rerank_input: str) -> List[Dict[str, Any]]:
        """Fallback : TEI /rerank sur le texte choisi (rerank_text, FirstP ou MaxP, spec §4.8)."""
        return tei_rerank(self.tei_rerank, query, docs, [rerank_text_for(rerank_input, query, d) for d in docs])

    def _search(self, mode: str, query: str, lang: str, index: str, size: int,
                filters: Optional[Dict[str, Any]], window: Optional[int], debug: bool,
                rerank_input: str) -> SearchResult:
        self._ensure_core(index)
        fqs = filter_queries(filters)
        rerank = mode.endswith("_rerank")
        rr_window = window or rerank_window(size)
        fl = FL + ((",rerank_text" if rerank_input == "title_meta" else ",body") if rerank else "")
        if mode in ("bm25", "bm25_rerank", "semantic", "semantic_rerank"):
            fetch = rr_window if rerank else size
            vector = mode.startswith("semantic")
            q = self._vector_query(query, fetch, fqs) if vector else BEST_FIELDS
            body = {"query": q, "limit": fetch, "fields": fl.split(","),
                    "params": self._chunk_params(query, fetch, fqs) if vector else {"sp_q": query}}
            path = f"/{index}/select"
        else:  # hybrid, hybrid_rerank — RRF natif. Chaque sous-requête rend `limit`
            # documents : `limit` sert donc de fenêtre RRF (rank_window_size côté ES).
            hwin = max(RRF_RANK_WINDOW, size, rr_window if rerank else 0)
            body = {"queries": {"lexical": BEST_FIELDS, "vector": self._vector_query(query, hwin, fqs)},
                    "limit": hwin, "fields": fl.split(","),
                    "params": {"combiner": True, "combiner.query": ["lexical", "vector"],
                               "combiner.algorithm": "rrf", "combiner.rrf.k": str(RRF_RANK_CONSTANT),
                               "sp_q": query,
                               **self._chunk_params(query, hwin, fqs)}}
            path = f"/{index}/hybrid"
            fetch = rr_window if rerank else size
        if fqs:
            body["filter"] = fqs  # fq : filtre aussi la partie lexicale et les parents
        resp = self.http.request("POST", f"{path}?wt=json", body)
        docs = resp["response"]["docs"][:fetch]
        steps = []
        if debug:
            steps.append({"label": f"Solr {path.rsplit('/', 1)[1]} ({fetch} documents)" + (
                              " — 1re étape, rerank applicatif ensuite" if rerank else ""),
                          "final": not rerank, "request": f"POST {path}", "query": body,
                          "took_ms": resp.get("responseHeader", {}).get("QTime"),
                          "total": int(resp["response"]["numFound"]),
                          "hits": debug_hits([make_hit(d["id"], d, d.get("score")) for d in docs])})
        if rerank:
            t0 = time.perf_counter()
            docs = self._rerank(query, docs, rerank_input)
            if debug:
                steps.append({"label": f"Rerank applicatif : TEI /rerank sur {rerank_input} ({len(docs)} documents)",
                              "final": True, "request": f"POST {self.tei_rerank}/rerank",
                              "query": {"query": query, "texts": f"<texte {rerank_input} des {len(docs)} documents>"},
                              "took_ms": round((time.perf_counter() - t0) * 1000), "total": len(docs),
                              "hits": debug_hits([make_hit(d["id"], d, d.get("score")) for d in docs])})
        hits = []
        for d in docs[:size]:
            if isinstance(d.get("publication_date"), str):
                d["publication_date"] = d["publication_date"][:10]
            hits.append(make_hit(d["id"], d, d.get("score")))
        fallback = rerank or (self.chunks and mode != "bm25")
        return SearchResult(self.name, mode, hits, int(resp["response"]["numFound"]), 0.0,
                            fallback=fallback, debug=steps if debug else None)


class SolrChunksBackend(SolrBackend):
    """Variante fallback : vecteurs par chunk calculés par l'application, requête native best-child."""
    name = "solr-chunks"
    chunks = True

    def capabilities(self) -> Dict[str, str]:
        return {"embedding": FALLBACK, "chunking": FALLBACK, "query_embedding": NATIVE,
                "hybrid_rrf": NATIVE, "rerank": FALLBACK, "rerank_maxp": FALLBACK, "semantic_passage": NATIVE}
