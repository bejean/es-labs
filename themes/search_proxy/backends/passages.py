"""Passage sémantique qui a motivé le match (spec docs/specs-search-multi-backend.md §4.9).

Étape 1, native dans chaque moteur : le meilleur chunk (`_best_chunks` des adaptateurs).
Étape 2, ici, identique pour les trois moteurs : la phrase du chunk la plus proche de la
requête, par similarité cosinus des embeddings `bge-m3` servis par TEI.
"""
import json
import math
import re
import urllib.request
from typing import Any, Dict, List

# Lots envoyés à TEI : sous la limite par requête de tei-embed (--max-client-batch-size, 32 par défaut).
EMBED_BATCH = 32
SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str) -> List[str]:
    """Phrases du texte (même découpage que le chunking calqué sur Elasticsearch)."""
    return [s.strip() for s in SENTENCE_SPLIT.split(text or "") if s.strip()]


def embed(url: str, texts: List[str], timeout: float = 120) -> List[List[float]]:
    """Embeddings bge-m3 par TEI (/v1/embeddings), par lots de EMBED_BATCH."""
    out: List[List[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        req = urllib.request.Request(f"{url}/v1/embeddings",
                                     json.dumps({"input": texts[i:i + EMBED_BATCH], "model": "BAAI/bge-m3"}).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            out += [d["embedding"] for d in sorted(json.load(resp)["data"], key=lambda d: d["index"])]
    return out


def _cosine(a: List[float], b: List[float]) -> float:
    den = math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / den if den else 0.0


def nearest_sentences(query: str, chunks: List[str], embed_fn) -> List[Dict[str, Any]]:
    """Pour chaque chunk : ses phrases, l'indice de la plus proche de la requête et son cosinus.

    `embed_fn(texts)` renvoie les embeddings (un seul appel groupé : requête + toutes les phrases).
    """
    sentences = [split_sentences(c) for c in chunks]
    flat = [s for ss in sentences for s in ss]
    if not flat:
        return [{"sentences": ss, "best": None, "similarity": None} for ss in sentences]
    vectors = embed_fn([query] + flat)
    qv, k, out = vectors[0], 1, []
    for ss in sentences:
        sims = [_cosine(qv, vectors[k + i]) for i in range(len(ss))]
        k += len(ss)
        best = max(range(len(sims)), key=sims.__getitem__) if sims else None
        out.append({"sentences": ss, "best": best, "similarity": round(sims[best], 4) if sims else None})
    return out
