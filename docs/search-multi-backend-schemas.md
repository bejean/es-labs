# Schémas de synthèse `search_proxy` : indexation, recherche, reranking, RAG

Un schéma par moteur (Elasticsearch, OpenSearch, Solr), plus deux schémas
communs : la préparation du corpus et le chemin des requêtes depuis l'UI.
Chaque schéma suit les quatre phases et montre qui appelle quel modèle.

Ces schémas décrivent l'état du code au 2026-12-01. Les choix, mesures et
écarts font autorité ailleurs :

- spec de l'outil : [`specs-search-multi-backend.md`](specs-search-multi-backend.md) ;
- écarts entre moteurs : [`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md) (renvois §n ci-dessous).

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
| Bas | départ de la recherche | moteur : recherche, reranking (natif pour Elasticsearch et OpenSearch, applicatif pour Solr), lecture du texte complet | génération RAG |

Mermaid place lui-même les blocs : la disposition est obtenue par l'ordre
des déclarations et le sens des flux, et elle change avec la version de
Mermaid (l'aperçu Markdown d'un IDE peut afficher tout autre chose). Les
schémas sont donc affichés en **images figées**, rendues par mermaid-cli
(Mermaid 12) ; le source Mermaid, sous chaque image, fait foi. Après toute
modification d'un source : `make docs-schemas` (mermaid-cli et Chromium
requis ; script `docs/tools/render_mermaid.py`), puis commiter source et
images ensemble.

Les modèles tournent dans la stack `llamacpp/`, sur l'hôte GPU désigné par
`infer-host` (résolu par le service `dns-infer` de la stack) :

| Service | Port | Modèle | Rôle |
|---|---|---|---|
| `tei-embed` | 8090 | `BAAI/bge-m3` (1024 dimensions) | embeddings des documents, des chunks et des requêtes |
| `tei-rerank` | 8091 | `BAAI/bge-reranker-v2-m3` | cross-encoder de reranking |
| `llamacpp` | 8080 | modèle GGUF configurable (`LLAMACPP_MODEL_*`) | génération RAG, API OpenAI `/v1/chat/completions` |

Ces trois services font **toute** l'inférence. Aucun nœud des moteurs
n'exécute de modèle, et les nœuds ML d'Elasticsearch ne servent pas : le moteur ne
fait qu'un appel HTTP vers TEI. Motivations (mêmes modèles pour les trois
moteurs, GPU plutôt que nœuds ML sur CPU) et nuances : spec §2.1
([`specs-search-multi-backend.md`](specs-search-multi-backend.md#21-où-tourne-linférence--jamais-dans-les-moteurs)).

## 1. Préparation du corpus (commune aux trois moteurs)

Le même dossier nettoyé alimente les quatre moteurs (`es`, `os`, `solr`,
`solr-chunks`) ; `search-proxy check` vérifie qu'ils contiennent les
mêmes id.

<!-- mermaid-png: illustrations/search-multi-backend-schemas-1-corpus.png -->
![Préparation du corpus](illustrations/search-multi-backend-schemas-1-corpus.png)

<details>
<summary>Source Mermaid (fait foi ; image régénérée par <code>make docs-schemas</code>)</summary>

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

</details>

Le post-traitement remplit `body` (texte de l'article), normalise la date et
les auteurs, et place la rubrique dans `url_path_dir1`.

## 2. Chemin d'une requête depuis l'UI `/compare`

Commun aux trois moteurs : l'UI lance une requête par colonne, en
parallèle ; le RAG d'une colonne part des hits déjà affichés, sans relancer
la recherche.

<!-- mermaid-png: illustrations/search-multi-backend-schemas-2-requete.png -->
![Chemin d'une requête depuis /compare](illustrations/search-multi-backend-schemas-2-requete.png)

<details>
<summary>Source Mermaid (fait foi ; image régénérée par <code>make docs-schemas</code>)</summary>

```mermaid
flowchart LR
  user["Navigateur"]
  ui["search_ui (Flask) :5001<br/>page /compare"]
  api["search_api (FastAPI) :8001<br/>/api/proxy/search, /rag, /facets"]
  ad["adaptateur SearchBackend<br/>es, os, solr, solr-chunks"]
  engines[("Elasticsearch :9200 · OpenSearch :9201 · Solr :8983")]
  rag["generate_answer (rag.py du prototype)"]
  llm{{"llama.cpp :8080<br/>LLM"}}

  user --> ui --> api --> ad --> engines
  api -- "RAG : hits affichés" --> ad
  ad -- "fetch(ids) : texte complet" --> rag
  rag -.-> llm
```

</details>

## 3. Elasticsearch

Tout est natif. Elasticsearch appelle TEI lui-même, par ses endpoints d'inférence
externes : `bge-m3` (service `openai`) et `rerank-fr` / `rerank-en`
(service `hugging_face`). Aucun modèle n'est déployé sur le nœud ML pour
ces index : l'inférence a été sortie du nœud ML, qui n'exécute les modèles
que sur CPU (spec §2.1, écarts §12).

<!-- mermaid-png: illustrations/search-multi-backend-schemas-3-elasticsearch.png -->
![Elasticsearch : indexation, recherche, reranking, RAG](illustrations/search-multi-backend-schemas-3-elasticsearch.png)

<details>
<summary>Source Mermaid (fait foi ; image régénérée par <code>make docs-schemas</code>)</summary>

```mermaid
---
config:
  themeVariables:
    fontSize: 22px
  flowchart:
    wrappingWidth: 300
---
flowchart LR
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef start fill:#f3f4f6,stroke:#374151,color:#111827

  subgraph GAUCHE["Départs"]
    direction TB
    idx0["1. Indexation<br/>search-proxy ingest"]:::start
    q0["2. Recherche<br/>search_api :8001"]:::start
  end

  subgraph ENG["Elasticsearch :9200"]
    subgraph IDX["1. Indexation"]
      pipe(["_bulk<br/>pipeline rerank-text"]):::native
      st(["semantic_text<br/>chunks : phrases"]):::native
      index[("index<br/>BM25 + bbq_hnsw")]:::native
    end
    subgraph SRCH["2. Recherche"]
      q(["bm25 : multi_match<br/>semantic : knn<br/>hybrid : rrf"]):::native
    end
    subgraph RR["3. Reranking"]
      rer(["text_similarity_reranker<br/>rerank-fr / rerank-en"]):::native
    end
    fetch(["_mget"]):::native
  end

  subgraph DROITE["Modèles et génération"]
    direction TB
    emb{{"TEI bge-m3<br/>:8090"}}:::model
    rrm{{"TEI reranker<br/>:8091"}}:::model
    subgraph RAG["4. Génération RAG"]
      gen["generate_answer"]
      llm{{"llama.cpp<br/>:8080"}}:::model
    end
  end

  idx0 --> pipe --> st --> index
  st -. "chunks" .-> emb
  q0 --> q
  q -. "requête" .-> emb
  q -- "fenêtre" --> rer
  rer -. "rerank_text" .-> rrm
  rer -- "hits" --> fetch --> gen
  gen -. "chat" .-> llm

  style GAUCHE fill:#f9fafb,stroke:#9ca3af
  style ENG fill:#eff6ff,stroke:#93c5fd
  style DROITE fill:#f0fdf4,stroke:#86efac
  style IDX fill:#ffffff,stroke:#9ca3af
  style SRCH fill:#ffffff,stroke:#9ca3af
  style RR fill:#ffffff,stroke:#9ca3af
  style RAG fill:#ffffff,stroke:#9ca3af
```

</details>

Points propres à Elasticsearch :

- **Découpage** : `semantic_text`, par phrases, 250 mots au plus, 1 phrase
  de recouvrement (écarts §5) ; `rerank_text` = titre + `meta_description`
  (pipeline d'ingestion `rerank-text`).
- **Requête sémantique** : `knn` avec `k` explicite plutôt que la requête
  `semantic`, qui limite le kNN au `size` de la requête (écarts §20).
- **Quantification** : `bbq_hnsw` par défaut sur `semantic_text`, d'où un
  index 2,5 à 4 fois plus petit qu'OpenSearch et Solr (écarts §6).
- **Filtres** : dans `knn.filter`, en pré-filtre (écarts §21).

## 4. OpenSearch

Tout est natif, par ml-commons : deux modèles distants (connecteurs vers
TEI), un pipeline d'ingestion et trois search pipelines. Un modèle distant
n'est qu'un connecteur HTTP : OpenSearch ne calcule rien lui-même (spec
§2.1).

<!-- mermaid-png: illustrations/search-multi-backend-schemas-4-opensearch.png -->
![OpenSearch : indexation, recherche, reranking, RAG](illustrations/search-multi-backend-schemas-4-opensearch.png)

<details>
<summary>Source Mermaid (fait foi ; image régénérée par <code>make docs-schemas</code>)</summary>

```mermaid
---
config:
  themeVariables:
    fontSize: 22px
  flowchart:
    wrappingWidth: 300
---
flowchart LR
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef start fill:#f3f4f6,stroke:#374151,color:#111827

  subgraph GAUCHE["Départs"]
    direction TB
    idx0["1. Indexation<br/>search-proxy ingest"]:::start
    q0["2. Recherche<br/>search_api :8001"]:::start
  end

  subgraph ENG["OpenSearch :9201"]
    subgraph IDX["1. Indexation"]
      pipe(["_bulk<br/>pipeline search-proxy-ingest"]):::native
      st(["champ semantic<br/>chunks : tokens fixes"]):::native
      index[("index<br/>BM25 + faiss float32")]:::native
    end
    subgraph SRCH["2. Recherche"]
      q(["bm25 : multi_match<br/>semantic : neural<br/>hybrid : pipeline RRF"]):::native
    end
    subgraph RR["3. Reranking"]
      rer(["processeur rerank<br/>(search pipeline)"]):::native
    end
    subgraph ML["ml-commons"]
      memb(["modèle bge-m3"]):::native
      mrr(["modèle reranker"]):::native
    end
    fetch(["_mget"]):::native
  end

  subgraph DROITE["Modèles et génération"]
    direction TB
    emb{{"TEI bge-m3<br/>:8090"}}:::model
    rrm{{"TEI reranker<br/>:8091"}}:::model
    subgraph RAG["4. Génération RAG"]
      gen["generate_answer"]
      llm{{"llama.cpp<br/>:8080"}}:::model
    end
  end

  idx0 --> pipe --> st --> index
  st -- "chunks" --> memb
  q0 --> q
  q -- "requête" --> memb
  memb -. "connecteur" .-> emb
  q -- "fenêtre" --> rer
  rer --> mrr
  mrr -. "rerank_text" .-> rrm
  rer -- "hits" --> fetch --> gen
  gen -. "chat" .-> llm

  style GAUCHE fill:#f9fafb,stroke:#9ca3af
  style ENG fill:#eff6ff,stroke:#93c5fd
  style DROITE fill:#f0fdf4,stroke:#86efac
  style IDX fill:#ffffff,stroke:#9ca3af
  style SRCH fill:#ffffff,stroke:#9ca3af
  style RR fill:#ffffff,stroke:#9ca3af
  style RAG fill:#ffffff,stroke:#9ca3af
  style ML fill:#ffffff,stroke:#9ca3af
```

</details>

Points propres à OpenSearch :

- **Découpage** : 250 tokens fixes, 10 % de recouvrement, alors qu'Elasticsearch et
  `solr-chunks` coupent par phrases (écarts §5).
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
  Elasticsearch et vectorise les chunks par TEI. Les chunks sont des documents
  enfants ; la requête reste native (`knn_text_to_vector` + `childrenOf`).

Le reranking par cross-encoder n'existe pas dans Solr : l'adaptateur
appelle TEI directement, après la recherche. Dans le schéma, ce reranking
applicatif (en orange) occupe la même place que le reranking natif d'Elasticsearch
et d'OpenSearch, pour la comparaison ; il s'exécute dans `search_api`, pas
dans Solr.

<!-- mermaid-png: illustrations/search-multi-backend-schemas-5-solr.png -->
![Solr : indexation, recherche, reranking, RAG](illustrations/search-multi-backend-schemas-5-solr.png)

<details>
<summary>Source Mermaid (fait foi ; image régénérée par <code>make docs-schemas</code>)</summary>

```mermaid
---
config:
  themeVariables:
    fontSize: 22px
  flowchart:
    wrappingWidth: 300
---
flowchart LR
  classDef native fill:#dbeafe,stroke:#1d4ed8,color:#0b1f4d
  classDef fallback fill:#ffedd5,stroke:#c2410c,color:#4a1d05
  classDef model fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef start fill:#f3f4f6,stroke:#374151,color:#111827

  subgraph GAUCHE["Départs (search_api :8001)"]
    direction TB
    subgraph APPI["1. Indexation"]
      idx0["search-proxy ingest"]:::start
      prep["rerank_text"]:::fallback
      chunk["solr-chunks :<br/>chunks + embeddings"]:::fallback
    end
    subgraph APPQ["2. Recherche"]
      q0["requête /compare"]:::start
    end
  end

  subgraph ENG["Solr 10.1 :8983"]
    subgraph IDX["1. Indexation"]
      upd(["/update<br/>chaîne textToVector"]):::native
      t2v(["body → body_vector"]):::native
      store(["model store<br/>bge-m3"]):::native
      index[("core<br/>parents + enfants")]:::native
    end
    subgraph SRCH["2. Recherche"]
      q(["bm25 : edismax<br/>semantic : knn_text_to_vector<br/>hybrid : /hybrid RRF"]):::native
    end
    subgraph RR["3. Reranking (applicatif)"]
      rer["TEI /rerank<br/>depuis search_api"]:::fallback
    end
    fetch(["/get"]):::native
  end

  subgraph DROITE["Modèles et génération"]
    direction TB
    emb{{"TEI bge-m3<br/>:8090"}}:::model
    rrm{{"TEI reranker<br/>:8091"}}:::model
    subgraph RAG["4. Génération RAG"]
      gen["generate_answer"]
      llm{{"llama.cpp<br/>:8080"}}:::model
    end
  end

  idx0 --> prep --> chunk
  chunk -. "chunks" .-> emb
  chunk -- "bloc" --> upd --> t2v --> index
  t2v --> store
  q0 --> q
  q -- "requête" --> store
  store -. "body, requête" .-> emb
  q -- "fenêtre" --> rer
  rer -. "rerank_text" .-> rrm
  rer -- "hits" --> fetch --> gen
  gen -. "chat" .-> llm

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

</details>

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

« Natif » désigne le composant qui **appelle** le modèle, jamais celui qui
l'exécute : toute l'inférence tourne dans TEI et llama.cpp (spec §2.1).
