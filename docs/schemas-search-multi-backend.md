# Schémas de synthèse `search_proxy` : indexation, recherche, reranking, RAG

Un schéma par moteur (Elasticsearch, OpenSearch, Solr), plus deux schémas
communs : la préparation du corpus et le chemin des requêtes depuis l'UI.
Chaque schéma suit les quatre phases et montre qui appelle quel modèle.

Ces schémas décrivent l'état du code au 2026-12-01. Les choix, mesures et
écarts font autorité ailleurs :

- spec de l'outil : [`specs-search-multi-backend.md`](specs-search-multi-backend.md) ;
- écarts entre moteurs : [`search-proxy-ecarts-moteurs.md`](search-proxy-ecarts-moteurs.md) (renvois §n ci-dessous).

## Légende

| Forme | Signification |
|---|---|
| Rectangle | service ou conteneur (port publié sur l'hôte) |
| Stade (bords arrondis) | traitement à l'intérieur d'un service (pipeline, processeur, requête) |
| Cylindre | stockage (index, core, dossier) |
| Hexagone | modèle servi par TEI ou llama.cpp |
| Flèche pleine | flux de données ou appel |
| Flèche pointillée | appel à un modèle |

Couleurs : bleu, natif du moteur ; orange, fallback applicatif (code de
`themes/search_proxy`) ; vert, modèles.

Les trois schémas de moteur (§3 à §5) suivent la même disposition, pour
la lecture comparative :

| | Gauche | Centre | Droite |
|---|---|---|---|
| Haut | départ de l'indexation | moteur : indexation | modèles d'embedding et de reranking |
| Bas | départ de la recherche | moteur : recherche, reranking (natif pour l'ES et OpenSearch, applicatif pour Solr), lecture du texte complet | génération RAG |

Mermaid place lui-même les blocs : la disposition est obtenue par l'ordre
des déclarations et le sens des flux, sans garantie au pixel près.

Les modèles tournent dans la stack `llamacpp/`, sur l'hôte GPU désigné par
`infer-host` (résolu par le service `dns-infer` de la stack) :

| Service | Port | Modèle | Rôle |
|---|---|---|---|
| `tei-embed` | 8090 | `BAAI/bge-m3` (1024 dimensions) | embeddings des documents, des chunks et des requêtes |
| `tei-rerank` | 8091 | `BAAI/bge-reranker-v2-m3` | cross-encoder de reranking |
| `llamacpp` | 8080 | modèle GGUF configurable (`LLAMACPP_MODEL_*`) | génération RAG, API OpenAI `/v1/chat/completions` |

## 1. Préparation du corpus (commune aux trois moteurs)

Le même dossier nettoyé alimente les quatre moteurs (`es`, `os`, `solr`,
`solr-chunks`) ; `search-proxy check` vérifie qu'ils contiennent les
mêmes id.

```mermaid
flowchart LR
  web["Sites : franceinfo, RFI English, blog Elastic"]
  crawler["Elastic Open Crawler<br/>(conteneur docker run)"]
  raw[("data/output/{corpus}<br/>1 JSON par page")]
  post["crawler_post_process.py<br/>(conteneur runner)"]
  clean[("data/output-clean/{corpus}<br/>lots de 10 articles")]
  cli["search-proxy ingest<br/>(conteneur search_api)"]
  es[("Elasticsearch :9200")]
  os[("OpenSearch :9201")]
  solr[("Solr :8983<br/>core = solr + solr-chunks")]
  check["search-proxy check<br/>(mêmes id partout)"]

  web --> crawler --> raw --> post --> clean --> cli
  cli --> es
  cli --> os
  cli --> solr
  clean -.-> check
  es -.-> check
  os -.-> check
  solr -.-> check
```

Le post-traitement remplit `body` (texte de l'article), normalise la date et
les auteurs, et place la rubrique dans `url_path_dir1`.

## 2. Chemin d'une requête depuis l'UI `/compare`

Commun aux trois moteurs : l'UI lance une requête par colonne, en
parallèle ; le RAG d'une colonne part des hits déjà affichés, sans relancer
la recherche.

```mermaid
flowchart LR
  user["Navigateur"]
  ui["search_ui (Flask) :5001<br/>page /compare"]
  api["search_api (FastAPI) :8001<br/>/api/proxy/search, /rag, /facets"]
  ad["adaptateur SearchBackend<br/>es, os, solr, solr-chunks"]
  engines[("ES :9200 · OpenSearch :9201 · Solr :8983")]
  rag["generate_answer (rag.py du prototype)"]
  llm{{"llama.cpp :8080<br/>LLM"}}

  user --> ui --> api --> ad --> engines
  api -- "RAG : hits affichés" --> ad
  ad -- "fetch(ids) : texte complet" --> rag
  rag -.-> llm
```

## 3. Elasticsearch

Tout est natif. L'ES appelle TEI lui-même, par ses endpoints d'inférence :
`bge-m3` (service `openai`) et `rerank-fr` / `rerank-en` (service
`hugging_face`). Les nœuds ML de l'ES n'ont que du CPU : les modèles sont
servis par TEI sur GPU (écarts §10, §12).

```mermaid
flowchart LR
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef start fill:#f3f4f6,stroke:#374151,color:#111827

  subgraph GAUCHE["Départs"]
    direction TB
    idx0["1. Départ de l'indexation<br/>data/output-clean → search-proxy ingest"]:::start
    q0["2. Départ de la recherche<br/>search_api :8001, adaptateur es<br/>(retrievers du prototype)"]:::start
  end

  subgraph ENG["Elasticsearch :9200"]
    subgraph IDX["1. Indexation"]
      bulk(["_bulk"]):::native
      pipe(["pipeline rerank-text<br/>rerank_text = titre + meta_description"]):::native
      st(["semantic_text body_semantic<br/>phrases, 250 mots, 1 phrase de recouvrement"]):::native
      index[("crawl-semantic-m3-{lang}-*<br/>BM25 + chunks nested, bbq_hnsw")]:::native
    end
    subgraph SRCH["2. Recherche"]
      q(["bm25 : multi_match<br/>semantic : knn + query_vector_builder<br/>hybrid : retriever rrf"]):::native
    end
    subgraph RR["3. Reranking"]
      rer(["retriever text_similarity_reranker<br/>endpoint rerank-fr / rerank-en, champ rerank_text"]):::native
    end
    fetch(["_mget : texte complet"]):::native
  end

  subgraph DROITE["Modèles (infer-host) et génération"]
    direction TB
    emb{{"TEI bge-m3<br/>:8090 — embeddings"}}:::model
    rrm{{"TEI bge-reranker-v2-m3<br/>:8091 — reranking"}}:::model
    subgraph RAG["4. Génération RAG (search_api)"]
      gen["build_passages + generate_answer"]
      llm{{"llama.cpp :8080 — LLM"}}:::model
    end
  end

  idx0 --> bulk --> pipe --> st --> index
  st -. "chunks → embeddings<br/>(endpoint bge-m3)" .-> emb
  q0 --> q
  q -. "requête → embedding" .-> emb
  q -- "candidats (fenêtre)" --> rer
  rer -. "(requête, rerank_text)" .-> rrm
  rer -- "hits affichés" --> fetch --> gen
  gen -. "/v1/chat/completions" .-> llm

  style GAUCHE fill:#f9fafb,stroke:#9ca3af
  style ENG fill:#eff6ff,stroke:#93c5fd
  style DROITE fill:#f0fdf4,stroke:#86efac
  style IDX fill:#ffffff,stroke:#9ca3af
  style SRCH fill:#ffffff,stroke:#9ca3af
  style RR fill:#ffffff,stroke:#9ca3af
  style RAG fill:#ffffff,stroke:#9ca3af
```

Points propres à l'ES :

- **Requête sémantique** : `knn` avec `k` explicite plutôt que la requête
  `semantic`, qui limite le kNN au `size` de la requête (écarts §20).
- **Quantification** : `bbq_hnsw` par défaut sur `semantic_text`, d'où un
  index 2,5 à 4 fois plus petit qu'OpenSearch et Solr (écarts §6).
- **Filtres** : dans `knn.filter`, en pré-filtre (écarts §21).

## 4. OpenSearch

Tout est natif, par ml-commons : deux modèles distants (connecteurs vers
TEI), un pipeline d'ingestion et trois search pipelines.

```mermaid
flowchart LR
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef start fill:#f3f4f6,stroke:#374151,color:#111827

  subgraph GAUCHE["Départs"]
    direction TB
    idx0["1. Départ de l'indexation<br/>data/output-clean → search-proxy ingest"]:::start
    q0["2. Départ de la recherche<br/>search_api :8001, adaptateur os"]:::start
  end

  subgraph ENG["OpenSearch :9201"]
    subgraph IDX["1. Indexation"]
      bulk(["_bulk"]):::native
      pipe(["pipeline search-proxy-ingest<br/>rerank_text = titre + meta_description"]):::native
      st(["champ semantic body_semantic<br/>250 tokens fixes, 10 % de recouvrement"]):::native
      index[("crawl-semantic-m3-{lang}-*<br/>BM25 + chunks nested, faiss float32")]:::native
    end
    subgraph SRCH["2. Recherche"]
      q(["bm25 : multi_match<br/>semantic : neural (kNN faiss)<br/>hybrid : hybrid + pipeline RRF"]):::native
    end
    subgraph RR["3. Reranking"]
      rer(["processeur de réponse rerank (ml_opensearch)<br/>pipelines search-proxy-rerank / -hybrid-rerank, champ rerank_text"]):::native
    end
    subgraph ML["ml-commons : modèles distants (connecteurs)"]
      memb(["modèle bge-m3"]):::native
      mrr(["modèle bge-reranker-v2-m3"]):::native
    end
    fetch(["_mget : texte complet"]):::native
  end

  subgraph DROITE["Modèles (infer-host) et génération"]
    direction TB
    emb{{"TEI bge-m3<br/>:8090 — embeddings"}}:::model
    rrm{{"TEI bge-reranker-v2-m3<br/>:8091 — reranking"}}:::model
    subgraph RAG["4. Génération RAG (search_api)"]
      gen["build_passages + generate_answer"]
      llm{{"llama.cpp :8080 — LLM"}}:::model
    end
  end

  idx0 --> bulk --> pipe --> st --> index
  st -- "chunks" --> memb
  q0 --> q
  q -- "requête" --> memb
  memb -. "embeddings" .-> emb
  q -- "candidats (fenêtre)" --> rer
  rer --> mrr
  mrr -. "(requête, rerank_text)" .-> rrm
  rer -- "hits affichés" --> fetch --> gen
  gen -. "/v1/chat/completions" .-> llm

  style GAUCHE fill:#f9fafb,stroke:#9ca3af
  style ENG fill:#eff6ff,stroke:#93c5fd
  style DROITE fill:#f0fdf4,stroke:#86efac
  style IDX fill:#ffffff,stroke:#9ca3af
  style SRCH fill:#ffffff,stroke:#9ca3af
  style RR fill:#ffffff,stroke:#9ca3af
  style RAG fill:#ffffff,stroke:#9ca3af
  style ML fill:#ffffff,stroke:#9ca3af
```

Points propres à OpenSearch :

- **Découpage** : en tokens fixes, alors que l'ES et `solr-chunks` coupent
  par phrases (écarts §5).
- **kNN faiss** : `ef_search` fixe, insensible au cycle de vie des segments
  Lucene (écarts §7).
- **Filtres** : `filter` à l'intérieur de `neural`, appliqué par faiss
  pendant la recherche (écarts §21).
- **Pagination** : `pagination_depth` de la requête `hybrid` (écarts §22).

## 5. Solr

Un même core sert deux variantes, alimentées par la même ingestion :

- **`solr` (natif)** : un vecteur par article, calculé par Solr lui-même
  (chaîne `textToVector` du module `language-models`). Solr n'a pas de
  découpage natif.
- **`solr-chunks` (fallback)** : l'application découpe l'article comme
  l'ES et vectorise les chunks par TEI. Les chunks sont des documents
  enfants ; la requête reste native (`knn_text_to_vector` + `childrenOf`).

Le reranking par cross-encoder n'existe pas dans Solr : l'adaptateur
appelle TEI directement, après la recherche. Dans le schéma, ce reranking
applicatif (en orange) occupe la même place que le reranking natif de l'ES
et d'OpenSearch, pour la comparaison ; il s'exécute dans `search_api`, pas
dans Solr.

```mermaid
flowchart LR
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef start fill:#f3f4f6,stroke:#374151,color:#111827

  subgraph GAUCHE["Départs (search_api :8001, adaptateur solr / solr-chunks)"]
    direction TB
    subgraph APPI["1. Départ de l'indexation"]
      idx0["data/output-clean → search-proxy ingest"]:::start
      prep["rerank_text = titre + meta_description"]:::fallback
      chunk["solr-chunks : découpage par phrases (250 mots)<br/>+ embeddings TEI par lots"]:::fallback
    end
    subgraph APPQ["2. Départ de la recherche"]
      q0["requête /compare"]:::start
    end
  end

  subgraph ENG["Solr 10.1 :8983 (module language-models)"]
    subgraph IDX["1. Indexation"]
      upd(["/update, chaîne textToVector"]):::native
      t2v(["body → body_vector<br/>(1 vecteur par article)"]):::native
      store(["text-to-vector-model-store<br/>modèle bge-m3"]):::native
      index[("core crawl-semantic-m3-{lang}-*<br/>parents : BM25 + body_vector<br/>enfants : chunk_vector")]:::native
    end
    subgraph SRCH["2. Recherche"]
      q(["bm25 : edismax par champ<br/>semantic : knn_text_to_vector (solr-chunks : + childrenOf)<br/>hybrid : /hybrid, combiner RRF"]):::native
    end
    subgraph RR["3. Reranking (search_api, applicatif)"]
      rer["TEI /rerank sur rerank_text, tri"]:::fallback
    end
    fetch(["/get : texte complet"]):::native
  end

  subgraph DROITE["Modèles (infer-host) et génération"]
    direction TB
    emb{{"TEI bge-m3<br/>:8090 — embeddings"}}:::model
    rrm{{"TEI bge-reranker-v2-m3<br/>:8091 — reranking"}}:::model
    subgraph RAG["4. Génération RAG (search_api)"]
      gen["build_passages + generate_answer"]
      llm{{"llama.cpp :8080 — LLM"}}:::model
    end
  end

  idx0 --> prep --> chunk
  chunk -. "chunks → embeddings" .-> emb
  chunk -- "parent + enfants (bloc)" --> upd --> t2v --> index
  t2v --> store
  q0 --> q
  q -- "requête" --> store
  store -. "body, requête → embedding" .-> emb
  q -- "candidats (fenêtre)" --> rer
  rer -. "(requête, rerank_text)" .-> rrm
  rer -- "hits affichés" --> fetch --> gen
  gen -. "/v1/chat/completions" .-> llm

  style GAUCHE fill:#f9fafb,stroke:#9ca3af
  style ENG fill:#eff6ff,stroke:#93c5fd
  style DROITE fill:#f0fdf4,stroke:#86efac
  style IDX fill:#ffffff,stroke:#9ca3af
  style SRCH fill:#ffffff,stroke:#9ca3af
  style RR fill:#ffffff,stroke:#9ca3af
  style RAG fill:#ffffff,stroke:#9ca3af
  style APPI fill:#ffffff,stroke:#9ca3af
  style APPQ fill:#ffffff,stroke:#9ca3af
```

Points propres à Solr :

- **Deux chemins vers TEI** : Solr joint TEI lui-même (`infer-host`, via
  `dns-infer`) pour `body_vector` et les requêtes ; l'application le joint
  par `host.docker.internal` pour les chunks et le rerank.
- **Fenêtre RRF** : réglée par `limit`, chaque sous-requête rendant `limit`
  documents (écarts §8).
- **Filtres** : `fq` plus `preFilter` ; pour `solr-chunks`, pré-filtre
  `{!child of=…}` sur les enfants (écarts §21).
- **Pagination rerankée** : `reRankDocs` grandit avec `start+rows`
  (écarts §22).

## 6. Synthèse : qui fait quoi

| Phase | Elasticsearch | OpenSearch | Solr (`solr`) | Solr (`solr-chunks`) |
|---|---|---|---|---|
| Découpage | natif, phrases | natif, tokens fixes | aucun | **application**, phrases |
| Embedding des documents | natif (endpoint `bge-m3` → TEI) | natif (ml-commons → TEI) | natif (`textToVector` → TEI) | **application** → TEI |
| Embedding de la requête | natif (`query_vector_builder`) | natif (`neural`) | natif (`knn_text_to_vector`) | natif (`knn_text_to_vector`) |
| Hybride RRF | natif (retriever `rrf`) | natif (search pipeline) | natif (`/hybrid`) | natif (`/hybrid`) |
| Reranking | natif (`text_similarity_reranker` → TEI) | natif (processeur `rerank` → TEI) | **application** → TEI | **application** → TEI |
| Texte pour le RAG | `_mget` | `_mget` | `/get` | `/get` |
| Génération RAG | `search_api` → llama.cpp | `search_api` → llama.cpp | `search_api` → llama.cpp | `search_api` → llama.cpp |
