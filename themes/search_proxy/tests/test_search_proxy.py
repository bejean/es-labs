"""Tests sans moteur : hit normalisé, matrice de capacités, modes, passages RAG."""
import pytest

from themes.search_proxy.backends import ENGINES, MODES, build_backend
from themes.search_proxy.backends.base import FALLBACK, NATIVE, NONE, make_hit
from themes.search_proxy.rag import build_passages

BRICKS = {"embedding", "chunking", "query_embedding", "hybrid_rrf", "rerank", "rerank_maxp", "semantic_passage"}


def test_make_hit_normalise():
    hit = make_hit("d1", {"title": "T", "url": "u", "author": "A", "meta_description": "m"}, None)
    assert hit == {"id": "d1", "title": "T", "url": "u", "snippet": "m", "score": 0.0,
                   "publication_date": None, "author": ["A"]}
    assert make_hit("d2", {}, 1.5, snippet="s")["snippet"] == "s"


def test_modes():
    assert set(MODES) == {"bm25", "semantic", "hybrid", "bm25_rerank", "semantic_rerank", "hybrid_rerank"}


@pytest.mark.parametrize("engine, expected", [
    ("es", {b: NATIVE for b in BRICKS}),
    ("os", dict({b: NATIVE for b in BRICKS}, rerank_maxp=FALLBACK)),
    ("solr", {"embedding": NATIVE, "chunking": NONE, "query_embedding": NATIVE,
              "hybrid_rrf": NATIVE, "rerank": FALLBACK, "rerank_maxp": FALLBACK, "semantic_passage": FALLBACK}),
    ("solr-chunks", {"embedding": FALLBACK, "chunking": FALLBACK, "query_embedding": NATIVE,
                     "hybrid_rrf": NATIVE, "rerank": FALLBACK, "rerank_maxp": FALLBACK, "semantic_passage": NATIVE}),
])
def test_capabilities(engine, expected):
    if engine == "es":
        pytest.importorskip("elasticsearch")
    assert engine in ENGINES
    assert build_backend(engine).capabilities() == expected  # constructeurs sans connexion


class FakeBackend:
    def fetch(self, ids, index):
        return {"a": {"title": "A plein", "url": "ua", "body": "texte complet A"}}


def test_build_passages():
    hits = [{"id": "a", "title": "A", "url": "ua", "score": 2.0, "snippet": "sa"},
            {"id": "b", "title": "B", "url": "ub", "score": 1.0, "snippet": "sb"}]
    passages, citations = build_passages(FakeBackend(), "idx", hits)
    assert passages == [{"title": "A plein", "url": "ua", "body": "texte complet A"},
                        {"title": "B", "url": "ub", "body": "sb"}]  # id introuvable → snippet
    assert [c["n"] for c in citations] == [1, 2]
    assert citations[1] == {"n": 2, "id": "b", "title": "B", "url": "ub", "score": 1.0, "snippet": "sb"}


# ---------- lot 7 : présélection, fenêtre de rerank, debug ----------

from themes.search_proxy.backends.base import RERANK_WINDOW_LIMIT, resolve_window  # noqa: E402
from themes.search_proxy.backends.solr import filter_queries  # noqa: E402


def test_resolve_window():
    assert resolve_window(None, 10) is None          # formule par défaut
    assert resolve_window(10, 10) == 10
    assert resolve_window(RERANK_WINDOW_LIMIT, 10) == RERANK_WINDOW_LIMIT
    for bad in (5, RERANK_WINDOW_LIMIT + 1):
        with pytest.raises(ValueError):
            resolve_window(bad, 10)


def test_solr_filter_queries():
    assert filter_queries(None) == []
    assert filter_queries({"author": ['A "B"', "C"], "section": ["monde"], "years": [2024, 2025]}) == [
        'author:("A \\"B\\"" OR "C")',
        'url_path_dir1:("monde")',
        "publication_date:([2024-01-01T00:00:00Z TO 2025-01-01T00:00:00Z}"
        " OR [2025-01-01T00:00:00Z TO 2026-01-01T00:00:00Z})",
    ]


def test_solr_chunks_prefilter_on_children():
    b = build_backend("solr-chunks")
    params = b._chunk_params("q", 10, ['author:("X")'])
    assert "preFilter=$sp_prefilter" in params["sp_chunks"]
    assert params["sp_prefilter"] == "{!child of=$sp_parents v=$sp_pf}"
    assert params["sp_pf"] == '(author:("X"))'
    assert "preFilter" not in b._chunk_params("q", 10, [])["sp_chunks"]
    native = build_backend("solr")._vector_query("q", 10, ['author:("X")'])["knn_text_to_vector"]
    assert native["preFilter"] == ['author:("X")'] and native["topK"] == 30


class RecordingHttp:
    def __init__(self):
        self.calls = []

    def request(self, method, path, body=None, **kw):
        self.calls.append((method, path, body))
        return {"took": 3, "hits": {"total": {"value": 0}, "hits": []}}


def test_opensearch_filters_window_debug():
    pytest.importorskip("elasticsearch")  # le prototype ES fournit les clauses de filtre
    b = build_backend("os")
    b.http = RecordingHttp()
    r = b.search("semantic_rerank", "q", "fr", "idx", 10, filters={"section": ["monde"]}, window=40, debug=True)
    _, path, body = b.http.calls[-1]
    neural = body["query"]["neural"]["body_semantic"]
    assert neural["k"] == 40 and body["size"] == 40              # fenêtre de rerank
    assert neural["filter"] == {"bool": {"filter": [{"terms": {"url_path_dir1.keyword": ["monde"]}}]}}
    assert path.endswith("search_pipeline=search-proxy-rerank")
    assert r.debug and r.debug[0]["query"] == body
    with pytest.raises(ValueError):
        b.search("bm25_rerank", "q", "fr", "idx", 10, window=5)


class FakeIndices:
    def __init__(self, task_type):
        self.task_type = task_type

    def get_field_mapping(self, index, fields):
        class R:
            body = {index: {"mappings": {"body_semantic": {"mapping": {"body_semantic": {
                "model_settings": {"task_type": self.task_type}}}}}}}
        return R()


class FakeEs:
    def __init__(self, task_type):
        self.indices = FakeIndices(task_type)


@pytest.mark.parametrize("task_type", ["text_embedding", "sparse_embedding"])
def test_es_semantic_leg(task_type):
    pytest.importorskip("elasticsearch")
    from themes.semantic_search.modules.nlp_semantic_search.semantic import SemanticRetriever
    r = SemanticRetriever(FakeEs(task_type))
    clauses = r._build_filters({"section": ["monde"]})
    assert clauses == [{"terms": {"url_path_dir1.keyword": ["monde"]}}]
    leg = r._semantic_leg("q", clauses, f"idx-{task_type}", 60)
    if task_type == "text_embedding":   # dense : k explicite, pré-filtre dans knn.filter
        assert leg["knn"]["k"] == 60 and leg["knn"]["filter"] == clauses
    else:                               # sparse (ELSER) : requête semantic, sans k
        assert leg == {"bool": {"must": [{"semantic": {"field": "body_semantic", "query": "q"}}],
                                "filter": clauses}}


# ---------- lot 6 : contrôle d'identité du corpus ----------

from themes.search_proxy.check import diff_ids  # noqa: E402


def test_diff_ids():
    rows = diff_ids({"source": {"a", "b", "c"}, "es": {"a", "b", "c"}, "os": {"a", "b", "x"}})
    assert [r["ok"] for r in rows] == [True, True, False]
    assert rows[0]["reference"] and not rows[1]["reference"]
    assert rows[2]["missing"] == ["c"] and rows[2]["extra"] == ["x"] and rows[2]["count"] == 3
    assert diff_ids({}) == []


# ---------- texte reranké : titre + meta, FirstP, MaxP (spec §4.8) ----------

from themes.search_proxy.backends import opensearch as os_backend  # noqa: E402
from themes.search_proxy.backends.rerank_input import (  # noqa: E402
    FIRSTP_WORDS, best_passage, firstp_text, rerank_text_for)


def test_firstp_text():
    body = " ".join(f"m{i}" for i in range(FIRSTP_WORDS + 100))
    text = firstp_text("Titre", body)
    assert text.startswith("Titre. m0 m1") and text.split()[-1] == f"m{FIRSTP_WORDS - 1}"
    assert firstp_text("Titre", "") == "Titre"
    assert firstp_text("", "a  b\n c") == "a b c"


def test_best_passage():
    filler = " ".join(["Phrase sans rapport avec le sujet."] * 60)       # 360 mots → plusieurs passages
    body = f"{filler} La recherche hybride combine BM25 et kNN avec RRF. {filler}"
    passage = best_passage("recherche hybride RRF", body)
    assert "recherche hybride" in passage and len(passage.split()) <= 250
    assert best_passage("absent", body) == best_passage("introuvable", body)  # sans terme commun : le 1er
    assert best_passage("q", "court.") == "court."


def test_rerank_text_for():
    doc = {"title": "T", "rerank_text": "T. meta", "body": "corps du document."}
    assert rerank_text_for("title_meta", "q", doc) == "T. meta"
    assert rerank_text_for("firstp", "q", doc) == "T. corps du document."
    assert rerank_text_for("maxp", "q", doc) == "corps du document."
    with pytest.raises(ValueError):
        rerank_text_for("autre", "q", doc)


def test_es_reranker_settings():
    pytest.importorskip("elasticsearch")
    from themes.semantic_search.modules.nlp_semantic_search.bm25_rerank import reranker_text_settings
    assert reranker_text_settings() == {"field": "rerank_text"}
    assert reranker_text_settings("firstp") == {"field": "rerank_firstp"}
    maxp = reranker_text_settings("maxp")
    assert maxp["field"] == "body" and maxp["chunk_rescorer"]["size"] == 1
    assert maxp["chunk_rescorer"]["chunking_settings"]["strategy"] == "sentence"
    with pytest.raises(ValueError):
        reranker_text_settings("autre")


class HitsHttp(RecordingHttp):
    def request(self, method, path, body=None, **kw):
        self.calls.append((method, path, body))
        return {"took": 3, "hits": {"total": {"value": 2}, "hits": [
            {"_id": "a", "_score": 2.0, "_source": {"title": "A", "body": "rien."}},
            {"_id": "b", "_score": 1.0, "_source": {"title": "B", "body": "la réponse est ici."}}]}}


def test_opensearch_rerank_input(monkeypatch):
    pytest.importorskip("elasticsearch")
    b = build_backend("os")
    b.http = HitsHttp()
    r = b.search("bm25_rerank", "q", "fr", "idx", 10, rerank_input="firstp")
    assert b.http.calls[-1][1].endswith("search_pipeline=search-proxy-rerank-firstp") and not r.fallback
    b.search("hybrid_rerank", "q", "fr", "idx", 10, rerank_input="firstp")
    assert b.http.calls[-1][1].endswith("search_pipeline=search-proxy-hybrid-rerank-firstp")

    seen = {}

    def fake_tei(url, query, docs, texts):  # inverse l'ordre, comme un reranker
        seen["texts"] = texts
        return [dict(d, score=float(i)) for i, d in enumerate(reversed(docs))]
    monkeypatch.setattr(os_backend, "tei_rerank", fake_tei)
    r = b.search("bm25_rerank", "q", "fr", "idx", 10, rerank_input="maxp", debug=True)
    _, path, body = b.http.calls[-1]
    assert "search_pipeline" not in path and "ext" not in body and body["size"] == 30
    assert r.fallback and [h["id"] for h in r.hits] == ["b", "a"]
    assert seen["texts"] == ["rien.", "la réponse est ici."] and len(r.debug) == 2
    b.search("hybrid_rerank", "q", "fr", "idx", 10, rerank_input="maxp")
    assert b.http.calls[-1][1].endswith("search_pipeline=search-proxy-hybrid")   # RRF seul
    with pytest.raises(ValueError):
        b.search("bm25_rerank", "q", "fr", "idx", 10, rerank_input="autre")


# ---------- passages sémantiques (spec §4.9) ----------

from themes.search_proxy.backends.base import SearchResult  # noqa: E402
from themes.search_proxy.backends.passages import nearest_sentences, split_sentences  # noqa: E402


def test_nearest_sentences():
    vectors = {"q": [1.0, 0.0], "Loin du sujet.": [0.0, 1.0], "Tout proche.": [0.9, 0.1], "Seule.": [0.5, 0.5]}
    out = nearest_sentences("q", ["Loin du sujet. Tout proche.", "Seule.", ""],
                            lambda texts: [vectors[t] for t in texts])
    assert out[0]["sentences"] == ["Loin du sujet.", "Tout proche."] and out[0]["best"] == 1
    assert out[1]["best"] == 0 and out[2] == {"sentences": [], "best": None, "similarity": None}
    assert split_sentences("Un. Deux ! Trois") == ["Un.", "Deux !", "Trois"]


class InnerHitsHttp(RecordingHttp):
    def request(self, method, path, body=None, **kw):
        self.calls.append((method, path, body))
        return {"hits": {"hits": [{"_id": "a", "_score": 0.8, "inner_hits": {"body_semantic_semantic_info.chunks": {
            "hits": {"hits": [{"_score": 0.8, "_source": {"text": "Chunk A."}}]}}}}]}}


def test_opensearch_best_chunks():
    pytest.importorskip("elasticsearch")
    b = build_backend("os")
    b.http, b._embed_model = InnerHitsHttp(), "m1"
    out = b._best_chunks("q", "fr", "idx", SearchResult("os", "semantic", [{"id": "a"}, {"id": "b"}], 2, 0.0))
    nested = b.http.calls[-1][2]["query"]["nested"]
    neural = nested["query"]["neural"]["body_semantic_semantic_info.chunks.embedding"]
    assert neural["filter"] == {"ids": {"values": ["a", "b"]}} and neural["k"] == 2  # filtre dans le kNN
    assert nested["score_mode"] == "max" and nested["inner_hits"]["size"] == 1
    assert out == {"a": {"text": "Chunk A.", "score": 0.8}}


class SolrChildrenHttp(RecordingHttp):
    def request(self, method, path, body=None, **kw):
        self.calls.append((method, path, body))
        if body.get("limit") == 0:
            return {"response": {"numFound": 3}}
        return {"response": {"docs": [{"id": "a#c2", "chunk_text": "A2", "score": 0.9},
                                      {"id": "a#c0", "chunk_text": "A0", "score": 0.7},
                                      {"id": "b#c1", "chunk_text": "B1", "score": 0.6}]}}


@pytest.mark.parametrize("engine, indicative", [("solr", True), ("solr-chunks", False)])
def test_solr_best_chunks(engine, indicative):
    b = build_backend(engine)
    b.http = SolrChildrenHttp()
    out = b._best_chunks("q", "fr", "idx", SearchResult(engine, "semantic", [{"id": "a"}, {"id": "b"}], 2, 0.0))
    body = b.http.calls[-1][2]
    assert "topK=3" in body["query"] and "preFilter=$sp_prefilter" in body["query"]
    assert body["params"]["sp_pf"] == 'id:("a" OR "b")'
    assert out == {"a": {"text": "A2", "score": 0.9, "indicative": indicative},
                   "b": {"text": "B1", "score": 0.6, "indicative": indicative}}


def test_passages_only_for_semantic_modes():
    pytest.importorskip("elasticsearch")
    b = build_backend("os")
    b.http = HitsHttp()
    r = b.search("bm25", "q", "fr", "idx", 10, passages=True)
    assert "passages_ms" not in r.extra and all("semantic_passage" not in h for h in r.hits)
