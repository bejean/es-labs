# Documents archivés

Documents qui ne décrivent plus l'état du projet. Ils sont conservés pour
l'historique des décisions et ne sont plus mis à jour. Pour l'état courant,
suivre le document de remplacement indiqué.

| Document | Archivé le | Raison | Remplacé par |
|---|---|---|---|
| [`spec-prototype-blog-search.md`](spec-prototype-blog-search.md) | 2026-11-30 | Spec d'origine du prototype de recherche du blog (mai 2026). Son contenu a été repris dans le plan vivant, qui y ajoute le statut ; elle décrit encore le pipeline `blog-router`, abandonné au profit de l'indexation directe par langue. | [`../specs-plan-prototype-blog-search.md`](../specs-plan-prototype-blog-search.md) |
| [`spec-embedding-externe-llamacpp.md`](spec-embedding-externe-llamacpp.md) | 2026-11-30 | Brouillon de spec d'un service d'embedding `llamacpp-embed` (GGUF servi par llama.cpp). L'implémentation a pris une autre voie : `tei-embed` (TEI, `BAAI/bge-m3`), appelé par l'endpoint ES externe `bge-m3`. | [`../../llamacpp/README.md`](../../llamacpp/README.md), cible `make crawl-setup-bge-m3` |
| [`llama-cpp-docker.md`](llama-cpp-docker.md) | 2026-11-30 | Notes générales sur llama.cpp sous Docker (images, flags, quantification, ARM). Toujours exactes comme aide-mémoire, mais redondantes avec la stack réelle. | [`../../llamacpp/README.md`](../../llamacpp/README.md) |
