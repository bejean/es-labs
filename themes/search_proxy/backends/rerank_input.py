"""Texte soumis au cross-encoder (docs/specs-search-multi-backend.md §4.8).

- `title_meta` : `rerank_text` = titre + meta_description (défaut historique).
- `firstp` : titre + 500 premiers mots du corps (FirstP). Définition unique :
  `firstp_text`, utilisée à l'ingestion (champ `rerank_firstp` d'Elasticsearch
  et d'OpenSearch, remplissage des index existants) et à la requête (Solr).
- `maxp` : meilleur passage du corps (MaxP). Natif dans Elasticsearch
  (`chunk_rescorer`) ; ailleurs, `best_passage` imite ce mécanisme : même
  découpage (phrases, 250 mots, 1 phrase de recouvrement), passage choisi par
  BM25, envoyé seul au reranker.
"""
import json
import math
import re
import urllib.request
from collections import Counter
from typing import Any, Dict, List

from themes.semantic_search.modules.nlp_semantic_search.bm25_rerank import RERANK_INPUTS  # noqa: F401

FIRSTP_WORDS = 500
# Découpage calqué sur le chunking `sentence` d'Elasticsearch (250 mots, 1 phrase de recouvrement).
CHUNK_WORDS = 250
BM25_K1, BM25_B = 1.2, 0.75  # valeurs par défaut de Lucene


def chunk_text(text: str, max_words: int = CHUNK_WORDS) -> List[str]:
    """Découpe par phrases, ≤ max_words mots par chunk, 1 phrase de recouvrement."""
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", text or "") if s.strip()]
    pieces: List[str] = []
    for s in sentences:  # une phrase plus longue que la limite est coupée en mots
        words = s.split()
        pieces += [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]
    chunks, cur, n = [], [], 0
    for p in pieces:
        w = len(p.split())
        if cur and n + w > max_words:
            chunks.append(" ".join(cur))
            cur = [cur[-1]] if len(cur[-1].split()) + w <= max_words else []
            n = sum(len(c.split()) for c in cur)
        cur.append(p)
        n += w
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def firstp_text(title: str, body: str, words: int = FIRSTP_WORDS) -> str:
    """FirstP : titre + `words` premiers mots du corps (espaces normalisés)."""
    head = " ".join((body or "").split()[:words])
    title = (title or "").strip()
    if title and head:
        return f"{title}. {head}"
    return title or head


def _tokens(text: str) -> List[str]:
    return re.findall(r"\w+", (text or "").lower())


def best_passage(query: str, body: str) -> str:
    """MaxP : passage du corps le mieux noté par BM25 (statistiques prises sur les passages
    du document, comme l'index temporaire du chunk_rescorer). Sans terme commun : le 1er."""
    chunks = chunk_text(body)
    if len(chunks) <= 1:
        return chunks[0] if chunks else ""
    docs = [Counter(_tokens(c)) for c in chunks]
    lengths = [sum(d.values()) for d in docs]
    avgdl = sum(lengths) / len(lengths) or 1.0
    n = len(docs)
    best, best_score = 0, 0.0
    terms = set(_tokens(query))
    for i, (d, dl) in enumerate(zip(docs, lengths)):
        score = 0.0
        for t in terms:
            tf = d.get(t, 0)
            if not tf:
                continue
            df = sum(1 for x in docs if t in x)
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            score += idf * tf * (BM25_K1 + 1) / (tf + BM25_K1 * (1 - BM25_B + BM25_B * dl / avgdl))
        if score > best_score:
            best, best_score = i, score
    return chunks[best]


def rerank_text_for(rerank_input: str, query: str, doc: Dict[str, Any]) -> str:
    """Texte envoyé au cross-encoder pour un document (fallbacks applicatifs)."""
    if rerank_input == "title_meta":
        return doc.get("rerank_text") or doc.get("title") or ""
    if rerank_input == "firstp":
        return firstp_text(doc.get("title") or "", doc.get("body") or "")
    if rerank_input == "maxp":
        return best_passage(query, doc.get("body") or "") or doc.get("title") or ""
    raise ValueError(f"texte reranké inconnu : {rerank_input!r} (attendus : {', '.join(RERANK_INPUTS)})")


def tei_rerank(url: str, query: str, docs: List[Dict[str, Any]], texts: List[str],
               timeout: float = 300) -> List[Dict[str, Any]]:
    """TEI /rerank (un appel) : documents réordonnés, `score` = score du cross-encoder."""
    if not docs:
        return docs
    req = urllib.request.Request(f"{url}/rerank", json.dumps({"query": query, "texts": texts}).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ranked = json.load(resp)
    return [dict(docs[r["index"]], score=r["score"]) for r in ranked]
