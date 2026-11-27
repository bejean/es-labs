# Outil de test recherche vectorielle / sémantique / RAG multi-moteurs (`search_proxy`)

> Statut : **lot 3 fait**, 2026-11-27 — adaptateur Solr 10.1 en deux variantes,
> `solr` (natif) et `solr-chunks` (fallback chunks applicatif) (§4.2, §5.3).
> Lot 2 : interface, adaptateurs Elasticsearch et OpenSearch, CLI
> `setup / ingest / query / compare` (§4.1, §5.2). Lot 1 (POC) :
> go sur toutes les briques natives prévues, sauf la vectorisation des chunks
> par Solr (§5.1). Ce document fait
> autorité pour les décisions de la famille `themes/search_proxy/` ; le README
> et `CLAUDE.md` y renvoient.

## 1. Contexte et objectif

Le prototype `themes/semantic_search` (cf.
[`specs-plan-prototype-blog-search.md`](specs-plan-prototype-blog-search.md))
est entièrement couplé à Elasticsearch :

- DSL par mode dans `modules/nlp_semantic_search/` (`bm25.py`, `semantic.py`,
  `hybrid.py`, `bm25_rerank.py`, `hybrid_rerank.py`) ;
- champs `semantic_text` + endpoints `_inference` (ELSER, e5, `bge-m3` externe
  via TEI, rerankers importés par Eland) ;
- retrievers `rrf` et `text_similarity_reranker`, highlighter `semantic`,
  `_analyze`, `_ml/trained_models/.../_infer`, `mget`, agrégations ;
- aucune couche d'abstraction par moteur (l'interface `BaseSemanticSearch`
  est par *mode*, son constructeur prend un client ES).

Objectif : un outil de test qui exécute les mêmes scénarios (BM25,
sémantique, hybride, rerank, RAG) sur trois moteurs, dans leur dernière
version :

| Moteur | Version cible |
|---|---|
| Elasticsearch | 9.x (dernière ; le projet tourne en 9.4.1) |
| OpenSearch | 3.10.0 (GA 2026-11-17) |
| Apache Solr | 10.1.0 (GA 2026-10-27, Lucene 10.4, Java 21) |

**Choix structurant (utilisateur) :** rester **au plus près de l'offre native
de chaque moteur**.

## 2. Inférence : « tout natif » plutôt qu'« externe »

La question n'est pas *quel modèle*, mais *qui appelle le modèle*.

| | Tout natif (**retenu**) | Externe (écarté) |
|---|---|---|
| Embedding à l'indexation | le moteur (pipeline / update processor) appelle le modèle | Python calcule et envoie le vecteur |
| Embedding requête | le moteur (`semantic`, `neural`, `knn_text_to_vector`) | Python calcule, requête `knn` brute |
| Chunking | le moteur quand il sait le faire | Python |
| Fusion hybride | RRF natif du moteur | Python |
| Rerank | processeur natif du moteur | Python appelle TEI `/rerank` |
| Ce qu'on mesure | l'**offre produit** : configuration, latence réelle, limites | surtout HNSW / BM25 ; comparaison très équitable mais peu informative sur le produit |

**Règle d'équité :** natif partout, mais **tous les moteurs appellent les mêmes
serveurs de modèles** :

- embedding : TEI `BAAI/bge-m3` (service `tei-embed`, `infer-host:8090`,
  API OpenAI-compatible `/v1/embeddings`, 1024 dims) — déjà en place ;
- rerank : TEI `BAAI/bge-reranker-v2-m3` (service `tei-rerank`, port 8091,
  `/rerank`) dans `ollama/docker-compose.yml`.

Les écarts mesurés viennent alors du moteur, pas du modèle.

**Règle des manques :** quand une brique native manque, l'adaptateur le
déclare (`capability = none`). Un **fallback applicatif explicite** peut être
activé ; il est marqué (`fallback: true`) dans chaque résultat. Jamais de
substitution silencieuse.

## 3. Matrice des capacités natives

| Brique | Elasticsearch 9.x | OpenSearch 3.10 | Solr 10.1 |
|---|---|---|---|
| Modèle d'embedding externe | `_inference` service `openai` → TEI (en place : `elasticsearch/inference-endpoints/bge-m3.json`) | ml-commons remote connector → TEI `/v1/embeddings` (**validé**, `opensearch/connectors/bge-m3-embedding.json`) | module `language-models` (LangChain4j), `OpenAiEmbeddingModel` + `baseUrl` → TEI (**validé**, `solr/models/bge-m3.json`) |
| Champ « tout-en-un » | `semantic_text` | `semantic` (depuis 3.1) | aucun : `DenseVectorField` + `TextToVectorUpdateProcessorFactory` |
| Chunking natif | oui (`chunking_settings`) | oui (`chunking` : `fixed_token_length`, `delimiter` ; **validé**) | **non** (validé) : `TextToVectorUpdateProcessorFactory` ne vectorise ni les documents enfants ni un champ multivalué. Fallback : chunks découpés **et vectorisés côté application**, indexés en enfants ; la requête reste native (`knn_text_to_vector` + `childrenOf`, best-child) |
| Requête texte → vecteur | requête `semantic` | requête `neural` / `semantic` (**validé**) | `{!knn_text_to_vector model=… f=… topK=…}` (documenté expérimental, **validé**) |
| Hybride RRF | retriever `rrf` | requête `hybrid` + `score-ranker-processor` (RRF) ou `normalization-processor` | `CombinedQuerySearchHandler`, `combiner.algorithm=rrf`, `combiner.rrf.k` (10.1, **validé**) |
| Rerank cross-encoder | `text_similarity_reranker` | processeur de réponse `rerank` (`ml_opensearch`) + connecteur TEI `/rerank` (**validé**, pré/post-traitement Painless) | **absent**. Natif : LTR, ou late-interaction (`StrFloatLateInteractionVectorField`, modèle type ColBERT, autre modèle). Fallback : TEI `/rerank` côté application |
| Sparse (type ELSER) | ELSER | neural sparse | **absent** |
| Highlight sémantique | highlighter `semantic` | semantic highlighting (modèle dédié, à vérifier) | **absent** (highlighters lexicaux seulement) |
| Facettes / filtres | agrégations | agrégations | JSON facets |
| GPU indexation vecteurs | — | — | cuVS **inopérant en 10.1** (rester en 10.0.x si besoin) |

**Axe de comparaison commun :** dense `bge-m3` + BM25 + RRF. ELSER / sparse,
rerank cross-encoder sous Solr et highlight sémantique sous Solr sont hors axe
commun (fallback déclaré ou N/A).

## 4. Architecture retenue

Nouvel outil à côté du prototype : **`themes/search_proxy/`**. Le
`search_api` Elasticsearch existant reste intact.

- **Interface `SearchBackend`** (une classe par moteur, en natif) :
  - `setup(profile)` : schéma / mapping, enregistrement des modèles,
    pipelines ;
  - `ingest(docs)` ;
  - `search(mode, query, lang, size, filters)` ;
  - `fetch(ids)` : textes complets pour le RAG ;
  - `capabilities()` : matrice du §3 pour ce moteur.
- **Format de hit normalisé** : celui de `BaseSemanticSearch._format_hits`
  (`themes/semantic_search/modules/nlp_semantic_search/base_semantic_search.py`),
  enrichi de `engine`, `mode`, `took_ms`, `fallback`.
- **Artefacts de configuration natifs versionnés par moteur**, sur le modèle
  du dossier `elasticsearch/` :
  - `opensearch/` : connecteurs ml-commons, mapping `semantic`, search
    pipelines hybride / rerank ;
  - `solr/` : configset (schema, `solrconfig.xml` avec module
    `language-models` et handler combined query, model store JSON).
- **Adaptateur Elasticsearch** : réutilise les composants, templates et
  endpoints existants (`elasticsearch/components/crawler-mappings-semantic-m3-*.json`,
  `elasticsearch/inference-endpoints/bge-m3.json`) ; pas de duplication.
- **Données** : le même corpus (sortie crawler normalisée par
  `shared/post_process/crawler_post_process.py`) est ingéré dans les trois
  moteurs.
- **RAG** : réutilise `themes/semantic_search/rest_api/rag.py`
  (`generate_answer`, `resolve_model`, `resources/rag_config.yaml`) ; seul
  `fetch_passages` (aujourd'hui `mget` ES) passe par `backend.fetch`.
- **CLI** : `search-proxy setup|ingest|query|compare|rag --engine es,os,solr --mode …`,
  sortie côte à côte (top-k, scores, latences, marqueurs de fallback).
- **Infra** : `make up-dev-proxy` / `up-prod-proxy` ; `make down`, `ps`,
  `logs` et `stack-reset-all` incluent OpenSearch et Solr. Fichier
  `docker-compose.search-proxy.yml` (profils `opensearch`,
  `solr`), rattaché à `labs-net` et à `dns-infer` pour résoudre `infer-host`,
  `extra_hosts: host.docker.internal:host-gateway`, aucun montage hors projet.
- **Ressources** : ES + OpenSearch + Solr simultanés coûtent en RAM ; les
  profils permettent de n'en lancer que deux.
- **Conflit réseau (2026-11-27)** : `labs-net` (172.30.0.0/24) peut
  chevaucher un réseau d'un autre projet sur l'hôte (cas rencontré :
  `wp-platform_default`, 172.30.0.0/16) ; la création de `labs-net` échoue
  alors, ce qui bloque aussi la stack ES. Contournement appliqué : supprimer
  le réseau de l'autre projet après l'avoir arrêté. Le conflit reviendra si
  cet autre projet redémarre avant la stack labs ; seul un changement de
  sous-réseau de l'un des deux le règle durablement.

### 4.1 Implémentation (lot 2)

Code : `themes/search_proxy/` — `backends/base.py` (interface, hit normalisé,
`_bulk` commun), `backends/elasticsearch.py`, `backends/opensearch.py`,
`cli.py`, `httpclient.py` (client JSON stdlib, aucune dépendance ajoutée).

- **Modes** : les 5 du prototype (`bm25`, `semantic`, `hybrid`, `bm25_rerank`,
  `hybrid_rerank`), mêmes noms.
- **Adaptateur ES** : appelle tels quels les retrievers du prototype
  (`NlpSemanticSearchFactory`) ; aucune requête dupliquée. `setup` renvoie vers
  les cibles make existantes. Seule dépendance Python : `elasticsearch`
  (`themes/search_proxy/requirements.txt`).
- **Adaptateur OpenSearch** :
  - `setup` est idempotent. Il crée :
    - les réglages ml-commons ;
    - les modèles distants `bge-m3` et `bge-reranker-v2-m3` (attente du
      déploiement) ;
    - le pipeline d'ingestion `search-proxy-ingest` : script `rerank-text`
      de l'ES, plus la copie `body` → `body_semantic` ;
    - le template `crawl-semantic-m3-{lang}-*`, dont le mapping est **dérivé
      des composants ES** (mêmes champs, mêmes analyseurs) ;
    - trois search pipelines : RRF, rerank, et RRF + rerank.
  - Requête lexicale : `build_bm25_query` du prototype.
  - Fenêtres RRF et rerank, `rank_constant` : constantes du prototype.
  - Le rerank porte sur `rerank_text`, comme côté ES.
- **Hit normalisé** : clés de `_format_hits` du prototype (`id`, `title`,
  `url`, `snippet`, `score`, `publication_date`, `author`) ; le résultat porte
  `engine`, `mode`, `took_ms` (mesuré côté client) et `fallback`.

Usage (depuis la racine du dépôt ; `ES_URL`, `ES_USER`, `ES_PASSWORD`,
`OPENSEARCH_URL` et `INFER_HOST` sont surchargeables) :

```bash
python -m themes.search_proxy setup   --engine os --lang fr
python -m themes.search_proxy ingest  --engine es,os --input data/output-clean/elastic-blog-fr --index crawl-semantic-m3-fr-elastic-blog-fr --batch-size 2
python -m themes.search_proxy query   --engine os --mode hybrid --lang fr --index crawl-semantic-m3-fr-elastic-blog-fr "requête"
python -m themes.search_proxy compare --engine es,os --mode hybrid_rerank --lang fr --index crawl-semantic-m3-fr-elastic-blog-fr --queries-file docs/queries-test.txt
```

### 4.2 Implémentation (lot 3 : Solr)

Code : `themes/search_proxy/backends/solr.py`. Décision utilisateur
(2026-11-27) : tirer le meilleur de Solr en documentant les contournements,
**natif par défaut** et fallback comparable à côté. Deux moteurs pour la CLI,
qui lisent le **même core** :

| Moteur CLI | Vecteurs | Statut |
|---|---|---|
| `solr` | chaîne `textToVector` : `body` → `body_vector`, **un vecteur par document** (TEI tronque au-delà de 8 192 tokens) | natif ; capacité `chunking = none` |
| `solr-chunks` | chunks découpés et vectorisés **par l'application** (TEI `/v1/embeddings`), indexés en documents enfants `chunks` ; requête native `knn_text_to_vector` + `childrenOf`, score du meilleur chunk | fallback déclaré (`fallback: true` sauf en `bm25`) |

- **Un core par index**, créé à la première ingestion par CoreAdmin
  `CREATE configSet=search-proxy`. La langue vient du nom d'index
  (convention `crawl-semantic-m3-{lang}-*`, comme le template OpenSearch) et
  passe en propriété de core `search.proxy.lang` : le schéma choisit alors
  `text_fr` ou `text_en`, équivalents des analyseurs `french` / `english` de
  l'ES. Le configset est monté en lecture seule dans le `configSetBaseDir`
  de Solr (`/var/solr/data/configsets/search-proxy`).
- **Model store en mémoire.** Avec un configset partagé en lecture seule,
  Solr garde le model store en mémoire (« switching to use InMemory
  storage ») : le modèle `bge-m3` est perdu au redémarrage de Solr.
  L'adaptateur vérifie et réenregistre le modèle (`solr/models/bge-m3.json`)
  avant chaque ingestion ou recherche sur un core.
- **Une ingestion alimente les deux variantes** (`--engine solr` suffit) :
  `body_vector` par la chaîne native, chunks enfants par l'application, et
  `rerank_text` calculé comme le pipeline ES `rerank-text.json`. Les champs
  envoyés sont filtrés (la chaîne `textToVector` ne crée pas de champs).
- **Découpage du fallback** : par phrases, 250 mots au plus, une phrase de
  recouvrement, pour imiter la stratégie `sentence` de l'ES.
- **BM25** : `edismax`, `qf = title^3 meta_description^2 headings^2 body`,
  `tie = 0` (équivalent du `multi_match best_fields` du prototype).
- **Hybride** : `/hybrid` (CombinedQuerySearchHandler, RRF,
  `combiner.rrf.k` = `RRF_RANK_CONSTANT`). Il n'y a pas de paramètre de
  fenêtre : chaque sous-requête rend `limit` documents, donc `limit` sert de
  fenêtre RRF (`max(RRF_RANK_WINDOW, size)`) et la CLI tronque à `size`.
- **Rerank** : fallback applicatif, appel direct de TEI `/rerank` sur
  `rerank_text` des `rerank_window(size)` premiers documents (même champ et
  même fenêtre que l'ES).
- Variables surchargeables : `SOLR_URL`, `INFER_HOST`, `TEI_EMBED_URL`,
  `TEI_RERANK_URL`.

```bash
python -m themes.search_proxy ingest  --engine solr --input data/output-clean/elastic-blog-fr --index crawl-semantic-m3-fr-elastic-blog-fr --batch-size 10
python -m themes.search_proxy compare --engine es,os,solr,solr-chunks --mode hybrid --lang fr --index crawl-semantic-m3-fr-elastic-blog-fr "requête"
```

## 5. Lots

| Lot | Contenu | Statut |
|---|---|---|
| 0 | Ce document d'étude | **fait** (2026-11-27) |
| 1 | POC de faisabilité native, go/no-go par brique (§5.1) | **fait** (2026-11-27) |
| 2 | Interface `SearchBackend` + adaptateurs ES et OpenSearch + CLI `query` / `compare` | **fait** (2026-11-27), §4.1 et §5.2 |
| 3 | Adaptateur Solr 10.1 (+ fallbacks déclarés) | **fait** (2026-11-27), §4.2 et §5.3 |
| 4 | RAG multi-moteurs | à faire |
| 5 | Évaluation quantitative (qrels, nDCG@10, recall) | **hors périmètre**, voir [`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md) ; à réintégrer seulement sur accord explicite |

**Prochaine étape :** lot 4 (RAG multi-moteurs).

### 5.1 Résultats du lot 1 (POC)

Versions testées : OpenSearch 3.10.0, Solr 10.1.0 (Java 25), TEI `cpu-1.9`.
Corpus jouet de 3 à 4 documents FR.

| Brique | OpenSearch 3.10 | Solr 10.1 |
|---|---|---|
| Embedding via TEI à l'indexation | go | go (`body` → `body_vector`, 1024 dims) |
| Embedding requête natif | go (`neural`) | go (`knn_text_to_vector`) |
| Chunking natif | go (2 chunks attendus) | **no-go** → fallback : vecteurs de chunks calculés par l'application, requête native best-child OK |
| Hybride RRF natif | go (score 2/61 attendu) | go (score 2/61 attendu) |
| Rerank cross-encoder natif via TEI | go | N/A (absent) → fallback TEI `/rerank` côté application |

Constats à reporter dans les lots suivants :

- **Même modèle, mêmes scores** : la similarité cosinus de d1 vaut 0,81 dans
  les deux moteurs, ce qui confirme la règle d'équité du §2.
- **OpenSearch** :
  - un connecteur exige un champ `credential` non vide, même sans
    authentification (valeur factice) ;
  - la `description` d'un connecteur refuse `[ ] { }` ;
  - Painless n'accepte que `\\` et `\'` comme échappements : les
    caractères de contrôle passent par `Character.toString((char) N)` ;
  - le processeur `rerank` assemble lui-même les `document_fields`. L'ordre
    est le bon, mais les scores diffèrent d'un appel TEI direct sur
    `title + body`. Pour aligner les scores avec ES, reranker sur un champ
    unique (équivalent de `rerank_text`).
- **Solr** :
  - CombinedQuery fait toujours une recherche distribuée. En standalone,
    chaque URL d'accès au nœud doit être dans
    `-Dsolr.security.allow.urls` (`localhost`, `solr`, `host.docker.internal`) ;
  - avec `fields: ["id","score"]` seuls, le `score` renvoyé est celui d'une
    sous-requête, pas le score RRF (`maxScore` correct). Demander au moins
    un champ stocké ;
  - le configset est copié dans le core à sa création (`solr-precreate`) :
    après modification de `solr/configsets/search-proxy`, recréer le volume
    `solr-data` ou passer par les API Schema / Config.

Les modèles du POC OpenSearch s'appellent `poc-bge-m3` et
`poc-bge-reranker-v2-m3`, pour que le nettoyage du script ne supprime pas les
modèles de l'outil (`bge-m3`, `bge-reranker-v2-m3`).

Rejouer le POC (TEI 8090/8091, OpenSearch sur 9201, Solr sur 8983) :

```bash
(cd ollama && docker compose --profile ollama up -d tei-embed tei-rerank)
make up-dev-proxy            # pile search + OpenSearch + Solr ; `make down` arrête tout
themes/search_proxy/poc/poc-solr.sh
themes/search_proxy/poc/poc-opensearch.sh
```

Les deux scripts passent dans la configuration cible (moteurs sur
`labs-net`, TEI joint par `infer-host` via `dns-infer`). Hors `labs-net`,
préfixer les scripts par `INFER_HOST=host.docker.internal`.

### 5.2 Résultats du lot 2

Corpus : `data/output-clean/elastic-blog-fr` (490 articles), indexé dans les
deux moteurs sous `crawl-semantic-m3-fr-elastic-blog-fr` via `ingest`. TEI
`bge-m3` tournait sur GPU (RTX 2070 Super, 8 Go), en mode indexation.

Requête « comment améliorer la pertinence de la recherche sémantique »,
top 5 :

| Mode | ES (ms) | OpenSearch (ms) | Recouvrement top 5 |
|---|---|---|---|
| bm25 | 83 | 38 | 4/5 |
| semantic | 32 | 58 | **1/5** |
| hybrid | 89 | 237 | 3/5 |
| bm25_rerank | 7 260 | 5 898 | 4/5 |
| hybrid_rerank | 4 915 | 5 508 | 5/5 |

Les latences sont mesurées côté client, sur une seule requête : elles sont
indicatives. Les deux rerankers tournent sur CPU (Eland dans l'ES, TEI pour
OpenSearch).

Constats :

- **Sémantique pur : 1/5 malgré le même modèle.** Ce n'est pas un problème
  de `k` : le classement OpenSearch est identique de k=5 à k=200. Les scores
  sont très serrés (0,79 à 0,81 dans les deux moteurs), et deux différences
  de configuration suffisent à les réordonner :
  - le découpage : `sentence` / 250 mots / 1 phrase de recouvrement côté ES,
    `fixed_token_length` 250 / 10 % côté OpenSearch, qui n'a pas de découpage
    par phrase ;
  - la quantification `bbq_hnsw` côté ES, absente du mapping OpenSearch.

  Les isoler est un candidat naturel pour l'évaluation (lot 5).
- **Le rerank réaligne** les deux moteurs (5/5 en `hybrid_rerank`) : même
  cross-encoder, même champ `rerank_text`.
- **OpenSearch, ingestion :**
  - la création implicite d'un index par `_bulk` échoue avec un champ
    `semantic` (« Failed to find model ») : l'adaptateur crée l'index
    explicitement ;
  - le connecteur d'embedding plafonne les lots envoyés à TEI
    (`input_docs_processed_step_size: 32`) ;
  - il porte un `client_config.read_timeout` de 300 s : sur CPU, un lot de
    chunks dépasse le délai par défaut de 30 s.
- **TEI GPU, mémoire :** avec `TEI_MAX_BATCH_TOKENS=262144` (`ollama/.env`),
  TEI regroupe trop de tokens pour une carte de 8 Go. Il plante en CUDA OOM
  dès que les lots `_bulk` sont gros, que l'appelant soit OpenSearch ou ES.
  Contournement : `--batch-size 2` pour OpenSearch, `1` pour ES. Correctif
  durable : baisser cette valeur pour un GPU local de 8 Go. Elle n'a pas été
  modifiée, car elle relève de la configuration de l'utilisateur.
- **Ingestion sur CPU :** TEI met plusieurs minutes pour 10 articles. Sur CPU,
  indexer le corpus n'est pas réaliste ; utiliser le mode indexation GPU
  (overlay `docker-compose.embed-gpu.yml`).

### 5.3 Résultats du lot 3

Même corpus (490 articles) et même requête qu'au §5.2, top 5. Le core Solr
`crawl-semantic-m3-fr-elastic-blog-fr` contient 490 documents et 3 645 chunks
enfants. TEI `bge-m3` sur GPU pendant l'ingestion et la comparaison.

| Mode | ES (ms) | OS (ms) | `solr` (ms) | `solr-chunks` (ms) | Recouvrement avec ES : OS / `solr` / `solr-chunks` |
|---|---|---|---|---|---|
| bm25 | 12 | 40 | 18 | 7 | 4/5 · 3/5 · 3/5 |
| semantic | 49 | 50 | 28 | 39 | 1/5 · 2/5 · 2/5 |
| hybrid | 60 | 281 | 79 | 81 | 3/5 · 1/5 · 2/5 |
| bm25_rerank | 7 893 | 4 934 | 5 126 | 5 454 | 4/5 · 4/5 · 4/5 |
| hybrid_rerank | 4 463 | 5 967 | 5 515 | 5 943 | 5/5 · 3/5 · 3/5 |

Une seule requête, latences mesurées côté client : résultats indicatifs.

Constats :

- **BM25 : 3/5 malgré les mêmes champs et poids.** Le 1er résultat est
  identique ; les écarts suivants viennent des analyseurs (`text_fr` de Solr
  et `french` de l'ES n'ont pas exactement les mêmes filtres) et du calcul
  `edismax` face au `multi_match`. Non isolé : candidat pour le lot 5.
- **Sémantique : le découpage applicatif ne rapproche pas Solr de l'ES** sur
  cette requête (2/5 dans les deux variantes). Comme au §5.2, les scores sont
  très serrés et le classement dépend du découpage et de la quantification.
- **Le rerank fallback reproduit le rerank natif** : en `bm25_rerank`, les
  trois premiers résultats sont identiques dans les quatre moteurs (même
  cross-encoder, même champ `rerank_text`). En `hybrid_rerank`, l'écart vient
  du pool de candidats de la fusion, pas du reranker.
- **Coût de l'ingestion Solr** : la chaîne native appelle TEI document par
  document, et le fallback appelle TEI pour les chunks. L'ingestion des 490
  articles demande le mode indexation GPU de TEI.
- **Solr, pièges rencontrés** :
  - le `configSetBaseDir` est `/var/solr/data/configsets`, pas le dossier
    `server/solr/configsets` utilisé par `solr-precreate` ;
  - un configset partagé en lecture seule met le model store en mémoire
    (voir §4.2) ;
  - la substitution de propriété fonctionne dans l'attribut `type` d'un champ
    du schéma (`text_${search.proxy.lang:fr}`).

## 6. Vérification prévue

- Lot 1 : `themes/search_proxy/poc/poc-{solr,opensearch}.sh`, idempotents,
  sortie PASS/FAIL (7 PASS Solr, 8 PASS OpenSearch le 2026-11-27).
- Lot 2 (fait) : les 5 modes × 2 moteurs sur `elastic-blog-fr` (§5.2) ;
  `compare --queries-file` et `fetch` vérifiés.
- Lot 3 (fait) : les 5 modes × 4 moteurs (`es`, `os`, `solr`,
  `solr-chunks`) sur `elastic-blog-fr` (§5.3), `fetch` Solr vérifié.
- Lot 4 : `search-proxy compare --engine es,os,solr --mode hybrid` sur
  [`queries-test.txt`](queries-test.txt) (mêmes documents attendus en tête
  sur les requêtes triviales, latences et fallbacks affichés) ;
  `search-proxy rag` sur [`rag-test.txt`](rag-test.txt).
- Tests pytest sur le format de hit normalisé et la matrice de capacités.

## 7. Sources

- Solr : [changes 10.1](https://solr.apache.org/docs/10_1_0/changes/Changes.html),
  [release notes 10.1](https://cwiki.apache.org/confluence/spaces/SOLR/pages/451978995/Apache+Solr+10.1+Release+Notes),
  [major changes in Solr 10](https://solr.apache.org/guide/solr/latest/upgrade-notes/major-changes-in-solr-10.html),
  [text-to-vector](https://solr.apache.org/guide/solr/latest/query-guide/text-to-vector.html),
  [dense vector search](https://solr.apache.org/guide/solr/latest/query-guide/dense-vector-search.html),
  [combined query](https://solr.apache.org/guide/solr/latest/query-guide/json-combined-query-dsl.html),
  [query re-ranking](https://solr.apache.org/guide/solr/latest/query-guide/query-re-ranking.html),
  [Sease – Solr 10](https://sease.io/2026/03/apache-solr-10-what-is-new-for-vector-search-and-ltr.html).
- OpenSearch : [releases](https://opensearch.org/releases/),
  [champ `semantic`](https://docs.opensearch.org/latest/mappings/supported-field-types/semantic/),
  [hybrid search](https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/index/),
  [rerank cross-encoder](https://docs.opensearch.org/latest/search-plugins/search-relevance/rerank-cross-encoder/),
  [connecteurs](https://docs.opensearch.org/latest/ml-commons-plugin/remote-models/connectors/).
- Comparatif (éditeur concurrent, à lire avec recul) :
  [Elastic – semantic_text vs OpenSearch semantic field](https://www.elastic.co/search-labs/blog/elasticsearch-semantic-text-vs-opensearch-semantic-field).
