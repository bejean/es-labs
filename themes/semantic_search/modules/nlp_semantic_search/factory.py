"""Build a retriever for one of the 5 blog search modes."""
from .base_semantic_search import BaseSemanticSearch


class NlpSemanticSearchFactory:
    """Build a retriever for the requested ``mode``.

    Available modes:
      - ``bm25``          — BM25 only over `title^3, meta_description^2, body`.
      - ``bm25_rerank``   — BM25 first stage + Elastic Rerank (rerank-en) or
                             bge-reranker-v2-m3 (rerank-fr) second stage.
      - ``semantic``      — `semantic_text` field only (ELSER for en, E5 for fr).
      - ``hybrid``        — RRF fusion of BM25 and semantic retrievers.
      - ``hybrid_rerank`` — RRF fusion first stage + text_similarity_reranker
                             second stage (used by the RAG endpoint).
    """

    @staticmethod
    def build(mode: str, *, es_client) -> BaseSemanticSearch:
        from .bm25 import Bm25Retriever
        from .bm25_rerank import Bm25RerankRetriever
        from .hybrid import HybridRetriever
        from .hybrid_rerank import HybridRerankRetriever
        from .semantic import SemanticRetriever

        registry = {
            "bm25": Bm25Retriever,
            "bm25_rerank": Bm25RerankRetriever,
            "semantic": SemanticRetriever,
            "hybrid": HybridRetriever,
            "hybrid_rerank": HybridRerankRetriever,
        }
        if mode not in registry:
            raise ValueError(f"Unknown semantic search mode: {mode!r}")
        return registry[mode](es_client=es_client)
