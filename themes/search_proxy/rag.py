"""Passages RAG à partir des hits d'un moteur (cf. spec §4).

Même logique que `fetch_passages` du prototype
(themes/semantic_search/rest_api/rag.py), mais le texte complet est lu par
`backend.fetch` : la génération (`generate_answer`) reste celle du prototype.
"""
from typing import Any, Dict, List, Tuple

from .backends import SearchBackend


def build_passages(backend: SearchBackend, index: str,
                   hits: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """`(passages, citations)` : passages = texte complet pour le LLM, citations = métadonnées du hit."""
    ids = [h["id"] for h in hits]
    sources = backend.fetch(ids, index) if ids else {}
    passages, citations = [], []
    for n, h in enumerate(hits, start=1):
        src = sources.get(h["id"], {})
        passages.append({
            "title": src.get("title") or h.get("title"),
            "url": src.get("url") or h.get("url"),
            "body": src.get("body") or h.get("snippet") or "",
        })
        citations.append({"n": n, "id": h["id"], "title": h.get("title"), "url": h.get("url"),
                          "score": h.get("score", 0.0), "snippet": h.get("snippet")})
    return passages, citations
