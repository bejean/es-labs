"""Tests sans moteur : hit normalisé, matrice de capacités, modes, passages RAG."""
import pytest

from themes.search_proxy.backends import ENGINES, MODES, build_backend
from themes.search_proxy.backends.base import FALLBACK, NATIVE, NONE, make_hit
from themes.search_proxy.rag import build_passages

BRICKS = {"embedding", "chunking", "query_embedding", "hybrid_rrf", "rerank"}


def test_make_hit_normalise():
    hit = make_hit("d1", {"title": "T", "url": "u", "author": "A", "meta_description": "m"}, None)
    assert hit == {"id": "d1", "title": "T", "url": "u", "snippet": "m", "score": 0.0,
                   "publication_date": None, "author": ["A"]}
    assert make_hit("d2", {}, 1.5, snippet="s")["snippet"] == "s"


def test_modes():
    assert set(MODES) == {"bm25", "semantic", "hybrid", "bm25_rerank", "semantic_rerank", "hybrid_rerank"}


@pytest.mark.parametrize("engine, expected", [
    ("es", {b: NATIVE for b in BRICKS}),
    ("os", {b: NATIVE for b in BRICKS}),
    ("solr", {"embedding": NATIVE, "chunking": NONE, "query_embedding": NATIVE,
              "hybrid_rrf": NATIVE, "rerank": FALLBACK}),
    ("solr-chunks", {"embedding": FALLBACK, "chunking": FALLBACK, "query_embedding": NATIVE,
                     "hybrid_rrf": NATIVE, "rerank": FALLBACK}),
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
