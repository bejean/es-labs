class NlpSemanticSearchFactory:
    """Mirror of NlpNerFactory / NlpKeywordsFactory for the semantic-search family.

    Backends (``knn``, ``hybrid``, ``rerank``) are stubs until implemented.
    """

    @staticmethod
    def build(search_type, **kwargs):
        if search_type in {"knn", "hybrid", "rerank"}:
            raise NotImplementedError(
                f"semantic_search backend '{search_type}' is not implemented yet"
            )
        raise ValueError("Unknown semantic search type: " + search_type)
