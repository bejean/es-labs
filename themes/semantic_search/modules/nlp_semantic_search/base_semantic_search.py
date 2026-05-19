from abc import ABC, abstractmethod


class BaseSemanticSearch(ABC):
    """Abstract interface for semantic-search backends (KNN, hybrid, rerank)."""

    @abstractmethod
    def encode(self, texts):
        """Encode texts into dense vectors."""

    @abstractmethod
    def search(self, query, k=10):
        """Run a search for ``query`` and return the top-k hits."""

    @abstractmethod
    def rerank(self, query, hits):
        """Re-order ``hits`` according to relevance with ``query``."""
