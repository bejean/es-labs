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
