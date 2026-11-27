"""Registre des adaptateurs. Import paresseux : chaque moteur n'exige que ses dépendances."""
from .base import MODES, SearchBackend, SearchResult

ENGINES = ("es", "os", "solr", "solr-chunks")


def build_backend(engine: str) -> SearchBackend:
    if engine == "es":
        from .elasticsearch import ElasticsearchBackend
        return ElasticsearchBackend()
    if engine == "os":
        from .opensearch import OpenSearchBackend
        return OpenSearchBackend()
    if engine == "solr":
        from .solr import SolrBackend
        return SolrBackend()
    if engine == "solr-chunks":
        from .solr import SolrChunksBackend
        return SolrChunksBackend()
    raise ValueError(f"moteur inconnu : {engine!r} (attendus : {', '.join(ENGINES)})")


__all__ = ["ENGINES", "MODES", "SearchBackend", "SearchResult", "build_backend"]
