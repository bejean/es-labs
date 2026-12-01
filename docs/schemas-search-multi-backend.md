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
flowchart TB
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16

  clean[("data/output-clean")]
  api["search_api :8001<br/>adaptateur es → retrievers du prototype"]
  emb{{"TEI bge-m3<br/>infer-host:8090"}}:::model
  rr{{"TEI bge-reranker-v2-m3<br/>infer-host:8091"}}:::model
  llm{{"llama.cpp<br/>infer-host:8080"}}:::model

  subgraph ES["Elasticsearch :9200"]
    direction TB
    subgraph IDX["1. Indexation"]
      bulk(["_bulk"]):::native
      pipe(["default_pipeline rerank-text<br/>rerank_text = titre + meta_description"]):::native
      st(["semantic_text body_semantic<br/>découpage par phrases, 250 mots, 1 phrase de recouvrement"]):::native
      index[("index crawl-semantic-m3-{lang}-*<br/>BM25 + chunks nested en bbq_hnsw")]:::native
    end
    subgraph SRCH["2. Recherche"]
      bm25(["bm25 : multi_match"]):::native
      knn(["semantic : knn, query_vector_builder bge-m3"]):::native
      rrf(["hybrid : retriever rrf (bm25 + knn)"]):::native
    end
    subgraph RR["3. Reranking"]
      tsr(["retriever text_similarity_reranker<br/>endpoint rerank-fr / rerank-en, champ rerank_text"]):::native
    end
    mget(["_mget : texte complet"]):::native
  end

  subgraph RAG["4. Génération RAG (search_api)"]
    gen["build_passages + generate_answer"]
  end

  clean -- "search-proxy ingest" --> bulk --> pipe --> st --> index
  st -. "chunks → embeddings (endpoint bge-m3)" .-> emb
  api --> bm25 & knn & rrf
  knn -. "requête → embedding" .-> emb
  bm25 & knn & rrf --> index
  bm25 & knn & rrf -- "fenêtre de rerank" --> tsr
  tsr -. "(requête, rerank_text) × fenêtre" .-> rr
  tsr --> api
  api -- "hits affichés" --> mget --> gen
  gen -. "/v1/chat/completions" .-> llm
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
flowchart TB
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16

  clean[("data/output-clean")]
  api["search_api :8001<br/>adaptateur os"]
  emb{{"TEI bge-m3<br/>infer-host:8090"}}:::model
  rr{{"TEI bge-reranker-v2-m3<br/>infer-host:8091"}}:::model
  llm{{"llama.cpp<br/>infer-host:8080"}}:::model

  subgraph OS["OpenSearch :9201"]
    direction TB
    subgraph ML["ml-commons : modèles distants"]
      memb(["modèle bge-m3<br/>connecteur bge-m3-embedding.json"]):::native
      mrr(["modèle bge-reranker-v2-m3<br/>connecteur bge-reranker-v2-m3.json"]):::native
    end
    subgraph IDX["1. Indexation"]
      bulk(["_bulk (index créé par le template)"]):::native
      pipe(["pipeline search-proxy-ingest<br/>rerank_text = titre + meta_description"]):::native
      sem(["champ semantic body_semantic<br/>fixed_token_length 250 tokens, 10 % de recouvrement"]):::native
      index[("index crawl-semantic-m3-{lang}-*<br/>BM25 + chunks nested, faiss HNSW float32")]:::native
    end
    subgraph SRCH["2. Recherche"]
      bm25(["bm25 : multi_match"]):::native
      neural(["semantic : neural (kNN faiss)"]):::native
      hyb(["hybrid : requête hybrid<br/>+ pipeline search-proxy-hybrid (RRF)"]):::native
    end
    subgraph RR["3. Reranking"]
      proc(["processeur de réponse rerank (ml_opensearch)<br/>pipelines search-proxy-rerank / -hybrid-rerank"]):::native
    end
    mget(["_mget : texte complet"]):::native
  end

  subgraph RAG["4. Génération RAG (search_api)"]
    gen["build_passages + generate_answer"]
  end

  clean -- "search-proxy ingest" --> bulk --> pipe --> sem --> index
  sem -- "chunks" --> memb
  memb -. "embeddings" .-> emb
  api --> bm25 & neural & hyb
  neural -- "requête" --> memb
  bm25 & neural & hyb --> index
  bm25 & neural & hyb -- "fenêtre de rerank" --> proc
  proc --> mrr
  mrr -. "(requête, rerank_text) × fenêtre" .-> rr
  proc --> api
  api -- "hits affichés" --> mget --> gen
  gen -. "/v1/chat/completions" .-> llm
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
appelle TEI directement, après la recherche.

```mermaid
flowchart TB
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16

  clean[("data/output-clean")]
  emb{{"TEI bge-m3<br/>infer-host:8090"}}:::model
  rr{{"TEI bge-reranker-v2-m3<br/>infer-host:8091"}}:::model
  llm{{"llama.cpp<br/>infer-host:8080"}}:::model

  subgraph APPI["search_api :8001 : ingestion (adaptateur solr)"]
    direction TB
    prep["préparation : rerank_text = titre + meta_description"]:::fallback
    chunk["solr-chunks : découpage par phrases (250 mots)<br/>+ embeddings TEI par lots"]:::fallback
  end

  subgraph APPQ["search_api :8001 : requête (adaptateur solr / solr-chunks)"]
    direction TB
    qry["requête /compare : bm25, semantic ou hybrid"]
    rerank["3. Reranking applicatif<br/>TEI /rerank sur rerank_text, tri"]:::fallback
    gen["4. build_passages + generate_answer"]
  end

  subgraph SOLR["Solr 10.1 :8983 (module language-models)"]
    direction TB
    subgraph IDX["1. Indexation"]
      upd(["/update?update.chain=textToVector"]):::native
      t2v(["TextToVectorUpdateProcessor<br/>body → body_vector (1 vecteur par article)"]):::native
      store(["text-to-vector-model-store<br/>modèle bge-m3 (OpenAI langchain4j)"]):::native
      core[("core crawl-semantic-m3-{lang}-*<br/>parents : BM25 + body_vector<br/>enfants : chunk_vector")]:::native
    end
    subgraph SRCH["2. Recherche"]
      bm25(["bm25 : edismax par champ (disjonction)"]):::native
      knn(["semantic : knn_text_to_vector<br/>solr → body_vector ; solr-chunks → chunk_vector + childrenOf"]):::native
      hyb(["hybrid : /hybrid<br/>CombinedQuery, combiner RRF"]):::native
    end
    get(["/get : texte complet"]):::native
  end

  clean -- "search-proxy ingest" --> prep
  prep --> chunk
  chunk -. "chunks → embeddings" .-> emb
  chunk -- "parent + enfants (bloc)" --> upd
  upd --> t2v --> core
  t2v --> store
  store -. "body → embedding" .-> emb
  qry --> bm25 & knn & hyb
  knn --> store
  bm25 & knn & hyb --> core
  bm25 & knn & hyb -- "fenêtre de rerank" --> rerank
  rerank -. "(requête, rerank_text) × fenêtre" .-> rr
  rerank -- "hits affichés" --> get --> gen
  gen -. "/v1/chat/completions" .-> llm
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
