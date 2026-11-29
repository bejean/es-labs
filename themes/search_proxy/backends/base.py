"""Interface commune des adaptateurs de moteurs (cf. spec §4)."""
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

# Modes communs, mêmes noms que le prototype themes/semantic_search.
MODES = ("bm25", "semantic", "hybrid", "bm25_rerank", "semantic_rerank", "hybrid_rerank")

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
    def _search(self, mode: str, query: str, lang: str, index: str, size: int) -> SearchResult:
        ...

    def search(self, mode: str, query: str, lang: str, index: str, size: int = 10) -> SearchResult:
        if mode not in MODES:
            raise ValueError(f"mode inconnu : {mode!r} (attendus : {', '.join(MODES)})")
        t0 = time.perf_counter()
        result = self._search(mode, query, lang, index, size)
        result.took_ms = (time.perf_counter() - t0) * 1000
        return result

    @abstractmethod
    def fetch(self, ids: List[str], index: str) -> Dict[str, Dict[str, Any]]:
        """Documents complets (title, url, body) par id, pour le RAG."""

    def indices(self, pattern: str) -> List[str]:
        """Index ouverts dont le nom correspond à `pattern` (API `_cat` commune à ES et OpenSearch)."""
        rows = self.http.request("GET", f"/_cat/indices/{pattern}?format=json&h=index&expand_wildcards=open")
        return sorted(r["index"] for r in rows or [])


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
