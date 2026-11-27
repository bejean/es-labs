# Outil de test recherche vectorielle / sémantique / RAG multi-moteurs (`search_proxy`)

> Statut : **lot 1 (POC de faisabilité) fait**, 2026-11-27 — go sur toutes les
> briques natives prévues, sauf la vectorisation des chunks par Solr (§5.1).
> Pas encore d'outil `search_proxy` : seuls les scripts de POC existent. Ce document fait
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
- **Infra** : `docker-compose.search-proxy.yml` (profils `opensearch`,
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

## 5. Lots

| Lot | Contenu | Statut |
|---|---|---|
| 0 | Ce document d'étude | **fait** (2026-11-27) |
| 1 | POC de faisabilité native, go/no-go par brique (§5.1) | **fait** (2026-11-27) |
| 2 | Interface `SearchBackend` + adaptateurs ES et OpenSearch + CLI `query` / `compare` | à faire |
| 3 | Adaptateur Solr 10.1 (+ fallbacks déclarés) | à faire |
| 4 | RAG multi-moteurs | à faire |
| 5 | Évaluation quantitative (qrels, nDCG@10, recall) | **hors périmètre**, voir [`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md) ; à réintégrer seulement sur accord explicite |

**Prochaine étape :** lot 2.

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

Rejouer le POC (TEI 8090/8091, OpenSearch sur 9201, Solr sur 8983) :

```bash
(cd ollama && docker compose --profile ollama up -d tei-embed tei-rerank)
docker compose -f docker-compose.yml -f docker-compose.search-proxy.yml --profile opensearch --profile solr up -d dns-infer opensearch solr
themes/search_proxy/poc/poc-solr.sh
themes/search_proxy/poc/poc-opensearch.sh
```

Les deux scripts passent dans la configuration cible (moteurs sur
`labs-net`, TEI joint par `infer-host` via `dns-infer`). Hors `labs-net`,
préfixer les scripts par `INFER_HOST=host.docker.internal`.

## 6. Vérification prévue

- Lot 1 : `themes/search_proxy/poc/poc-{solr,opensearch}.sh`, idempotents,
  sortie PASS/FAIL (7 PASS Solr, 8 PASS OpenSearch le 2026-11-27).
- Lots 2-4 : `search-proxy compare --engine es,os,solr --mode hybrid` sur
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
