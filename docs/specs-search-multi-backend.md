# Outil de test recherche vectorielle / sémantique / RAG multi-moteurs (`search_proxy`)

> Statut : **lot 6 fait**, 2026-11-30 (corpus de référence franceinfo et
> RFI English identique dans les quatre moteurs, `search-proxy check`, §4.4,
> §5.6 ; ancien index franceinfo supprimé) ; **lot 7
> fait**, 2026-11-30 (`/compare` enrichi : présélection, fenêtre de rerank,
> debug, §4.5, §5.5) ; **lots 5 et 8 planifiés**, dans cet ordre
> (évaluation §4.6, CLI `rag` §4.7), non commencés. Lot 4 (2026-11-29) : page `/compare` de l'UI de recherche
> (approches d'un moteur ou moteurs pour une approche, rerank en option, RAG
> par colonne), API `/api/proxy/*`, mode `semantic_rerank` (§4.3, §5.4).
> Lot 3 : adaptateur Solr 10.1 en deux variantes,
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
  via TEI, rerankers `rerank-fr` / `rerank-en` externes `hugging_face` → TEI) ;
- retrievers `rrf` et `text_similarity_reranker`, highlighter `semantic`,
  `_analyze`, `_ml/trained_models/.../_infer`, `mget`, agrégations ;
- aucune couche d'abstraction par moteur (l'interface `BaseSemanticSearch`
  est par *mode*, son constructeur prend un client Elasticsearch).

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
  `/rerank`) dans `llamacpp/docker-compose.yml`.

Les écarts mesurés viennent alors du moteur, pas du modèle.

**Règle des manques :** quand une brique native manque, l'adaptateur le
déclare (`capability = none`). Un **fallback applicatif explicite** peut être
activé ; il est marqué (`fallback: true`) dans chaque résultat. Jamais de
substitution silencieuse.

### 2.1 Où tourne l'inférence : jamais dans les moteurs

Dans `search_proxy`, aucun nœud Elasticsearch, OpenSearch ou Solr n'exécute
de modèle, ni à l'indexation, ni à la recherche, ni au rerank, ni pour le
RAG. Les nœuds ML d'Elasticsearch ne servent pas. Le moteur ne fait qu'un **appel
HTTP** vers le serveur de modèles :

| Calcul | Serveur | Appelé par |
|---|---|---|
| Embeddings des documents, des chunks et des requêtes | TEI `tei-embed` (`bge-m3`, :8090) | Elasticsearch : endpoint `bge-m3`, service `openai` ; OpenSearch : modèle distant ml-commons (connecteur) ; Solr : `textToVector` et `knn_text_to_vector` (`OpenAiEmbeddingModel`) ; `solr-chunks` : l'application pour les chunks |
| Rerank (cross-encoder) | TEI `tei-rerank` (`bge-reranker-v2-m3`, :8091) | Elasticsearch : endpoints `rerank-fr` / `rerank-en`, service `hugging_face` ; OpenSearch : processeur `rerank` (connecteur) ; Solr : l'application |
| Génération RAG | llama.cpp (:8080) | `search_api` ; le moteur ne rend que le texte (`_mget`, `/get`) |

Deux raisons motivent ce choix :

1. **Équité** (règle ci-dessus) : un seul serveur et un seul modèle par
   tâche pour les trois moteurs. Un écart mesuré vient du moteur, pas d'un
   modèle différent ni d'une autre implémentation du même modèle.
2. **GPU** : TEI tourne sur l'hôte GPU (`infer-host`). Les nœuds ML d'un
   Elasticsearch auto-hébergé n'exécutent les modèles que sur CPU. Le rerank y prenait
   environ 10 s, contre environ 100 ms par TEI sur GPU (écarts §10 et §12,
   avec leurs sources).

Nuances :

- **Même modèle, pas forcément mêmes vecteurs.** Le texte envoyé à TEI
  dépend du moteur : découpage par phrases de 250 mots (Elasticsearch, `solr-chunks`),
  par tranches fixes de 250 tokens (OpenSearch), ou un seul vecteur par
  article (`solr`). Elasticsearch quantifie en plus les vecteurs (`bbq_hnsw`), là où
  OpenSearch les garde en float32 (écarts §5 et §6).
- **Ce qui reste dans le moteur** n'est pas de l'inférence : découpage
  (Elasticsearch, OpenSearch), BM25, recherche kNN (HNSW, faiss), fusion RRF.
- **Nœud ML au sens strict.** Le cluster Elasticsearch de dev est mono-nœud et ce nœud porte
  tous les rôles, dont `ml`. Il fait l'appel HTTP vers TEI, mais aucun
  modèle n'y est déployé pour `search_proxy`. Dans OpenSearch,
  `only_run_on_ml_node: false` laisse le nœud de données appeler le
  connecteur ; « déployer » un modèle distant revient à enregistrer ce
  connecteur, sans calcul local (écarts §15).
- **Les autres endpoints d'Elasticsearch.** `e5-multi`, `elser-en` et `lang-ident`
  (service `elasticsearch`, donc nœud ML) servent au prototype
  `themes/semantic_search` : index `crawl-semantic-{lang}-*`, détection de
  langue de `/api/search` quand `lang=auto`. `/api/proxy/*` exige une langue
  explicite et n'accepte que les index `crawl-semantic-m3-{lang}-*`
  (`themes/semantic_search/rest_api/proxy_router.py`). Ces index n'utilisent que `bge-m3`,
  `rerank-fr` et `rerank-en` (templates `crawl-{fr,en}-semantic-m3-template.json`,
  composants `crawler-mappings-semantic-m3-{fr,en}.json`, pipeline
  `rerank-text` en Painless seul).

Sources : la documentation Elastic n'écrit nulle part en toutes lettres
qu'un endpoint externe (`openai`, `hugging_face`) se passe de nœud ML. Elle
n'associe le nœud ML qu'aux endpoints du service `elasticsearch` (modèles
intégrés ou importés par Eland : [Inference API](https://www.elastic.co/docs/api/doc/elasticsearch/group/endpoint-inference),
[semantic_text setup](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/semantic-text-setup-configuration),
« inference endpoint through your ML node », consultés le 2026-12-01).
Les nœuds ML sur CPU seulement : écarts §12. OpenSearch : écarts §15.

Vérification (2026-12-01, stacks en marche, TEI et llama.cpp sur le GPU
d'`infer-host`) :

- **Configuration** : dans le dépôt (endpoints
  `elasticsearch/inference-endpoints/`, connecteurs `opensearch/connectors/`,
  modèle `solr/models/bge-m3.json`, templates et mappings Elasticsearch) et sur les
  moteurs (`_inference/_all`, mapping `body_semantic` des index
  `crawl-semantic-m3-*` → `bge-m3`, `_plugins/_ml/models/_search` : quatre
  modèles `REMOTE` seulement, model store Solr : `OpenAiEmbeddingModel` →
  `infer-host:8090`).
- **Scénario** : ingestion de 10 articles (`elastic-blog-fr`) dans un index
  `crawl-semantic-m3-fr-verif-ml` sur les trois moteurs ; `compare` dans les
  six modes sur `es`, `os`, `solr` et `solr-chunks` ; `/api/proxy/search`
  puis `/api/proxy/rag` pour `es`, `os` et `solr`.
- **Compteurs avant / après** : sur Elasticsearch, `inference_count` de tous les
  modèles du nœud ML (`.elser_model_2`, `.multilingual-e5-small`,
  `.rerank-v1`, `lang_ident_model_1`, `baai__bge-reranker-v2-m3`) reste à
  0. Sur OpenSearch, `_plugins/_ml/stats` passe de 0 à 14 requêtes
  `predict`, toutes dans la catégorie `remote` (connecteurs). Le rerank de
  Elasticsearch prend environ 100 ms (contre environ 10 s sur le nœud ML, écarts §12)
  et rend le même top 3 que les trois autres moteurs. Le RAG répond par
  llama.cpp (`gemma-3-4b-it-Q4_K_M`).
- **Non observé** : les compteurs de TEI, dont le port Prometheus (9000)
  n'est pas publié sur l'hôte GPU. La preuve positive est indirecte : Elasticsearch
  a reçu de TEI un 422 lors d'une première ingestion en lots de 20 (limite
  par requête de TEI, écarts §13 ; repris en `--batch-size 1` pour Elasticsearch,
  2 pour OpenSearch).

### 2.2 Ce que l'inférence externe change pour Elasticsearch

Analyse du 2026-12-01. **Aucune mesure de pertinence n'existe** (nDCG,
rappel : lot 5, §4.6) ; les constats ci-dessous viennent de comparaisons
de top N sur quelques requêtes. Deux effets sont à séparer : déplacer le
même modèle hors d'Elasticsearch, et changer de modèle, ce que le
déplacement a rendu possible.

**Même modèle, exécuté par TEI : pertinence inchangée.** Le rerank FR
utilisait déjà `bge-reranker-v2-m3`, importé par Eland sur le nœud ML.
Après le passage par TEI, le top 10 est identique (10/10, deux requêtes)
et la latence passe d'environ 10 s à environ 100 ms (écarts §12). Les seules
différences possibles sont numériques (float16 sur GPU, float32 sur CPU) ou
de longueur d'entrée (import Eland limité à 512 tokens), sans effet sur le
texte court de `rerank_text` (titre + meta_description).

**Changement de modèle : effet non mesuré.**

| Tâche | Avant (nœud ML, CPU) | Maintenant (TEI, GPU) | Effet attendu |
|---|---|---|---|
| Rerank EN | `.rerank-v1` (Elastic Rerank) | `bge-reranker-v2-m3` | inconnu : autre modèle |
| Embedding FR | `e5-multi` (multilingual-e5-small, 384 dimensions, 512 tokens) | `bge-m3` (1024 dimensions, 8 192 tokens) | gain probable (modèle plus grand, contexte plus long), non mesuré |
| Embedding EN | ELSER (sparse, anglais) | `bge-m3` (dense) | inconnu : ELSER fait de l'expansion lexicale |

Ce n'est pas l'appel externe qui peut améliorer la pertinence, c'est le
GPU : sur CPU, `bge-m3` serait trop lent pour indexer un corpus réel.

**Gain indirect : la vitesse.** À environ 10 s par rerank, il fallait une
petite fenêtre (20 documents) et un texte court. À environ 100 ms, la
fenêtre monte jusqu'à 100 documents (`RERANK_WINDOW_LIMIT`) : le reranker
voit plus de candidats. Reranker sur des passages du corps plutôt que sur
titre + meta_description devient aussi envisageable : FirstP et MaxP se
choisissent à la requête (§4.8), la comparaison chiffrée est au lot 5 (§4.6).

**Fonctions perdues ou dégradées :**

- **Taille des lots** : le service `openai` d'Elasticsearch envoie jusqu'à
  2 048 chunks par appel, sans réglage ; TEI en refuse plus de 64. Ingestion
  en petits lots (écarts §13).
- **Disponibilité** : si TEI tombe, l'indexation `semantic_text`, la
  recherche sémantique et le rerank échouent. Elasticsearch ne supervise ni
  ne redémarre TEI : c'est un service de plus à exploiter.
- **Gestion par Elasticsearch** : allocations adaptatives, déploiements
  gérés et page Trained Models de Kibana ne couvrent pas TEI.
- **Cache d'inférence** : le déploiement ML en avait un, pas l'appel
  externe (ce cache faussait de toute façon les mesures répétées, écarts §12).
- **Sparse** : plus d'ELSER pour l'anglais dans `search_proxy`.
- **Licence : neutre.** L'inférence tierce exige Enterprise, comme `rrf` et
  `text_similarity_reranker`, déjà utilisés (écarts §18).

**Autres gains :** latence du rerank divisée par environ 100, ingestion
d'un corpus réel faisable, mêmes modèles pour les trois moteurs, processeurs
et mémoire du nœud ML libérés, choix de tout modèle servi par TEI sans
import Eland.

Les comparaisons qui trancheraient la question de la pertinence sont
inscrites au lot 5 (§4.6).

### 2.3 Ce que l'inférence externe change pour OpenSearch

Analyse du 2026-12-01. Le projet n'a **jamais utilisé de modèle local**
OpenSearch : il appelle TEI depuis le POC du lot 1. Rien n'est mesuré ;
l'analyse s'appuie sur la documentation ml-commons et sur les constats des
écarts §13 à §15.

**Pertinence.** Avec le même modèle, l'endroit d'exécution ne change pas
le classement (constat Elasticsearch du §2.2). Mais `bge-m3` et
`bge-reranker-v2-m3` ne font pas partie des modèles préentraînés
d'OpenSearch : les exécuter en local demanderait de les convertir en
TorchScript ou ONNX et de les importer comme modèles locaux personnalisés
(non essayé). Les modèles préentraînés sont plus petits : deux
cross-encoders seulement, `ms-marco-MiniLM-L-6-v2` et `-L-12-v2`
(entraînés en anglais), et pour le multilingue deux modèles d'embedding,
`paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions) et
`distiluse-base-multilingual-cased-v1` (512). Les adopter ferait
probablement perdre en qualité sur le français (non mesuré).

**Différence avec Elasticsearch : le GPU existe en local.** Les nœuds ML
d'OpenSearch acceptent les GPU NVIDIA (CUDA 11.6) et AWS Inferentia. La
motivation GPU du §2.1 pèse donc moins ici. Le prix : une version ancienne
de CUDA, des bibliothèques natives dans le nœud, le GPU à transmettre au
conteneur, et l'inférence dans le processus du nœud (mémoire, disjoncteurs
à régler). Ici, le GPU est sur une autre machine (`infer-host`) : il
faudrait un nœud ML OpenSearch sur cette machine.

**Coûts des modèles distants (constatés) :**

- **Connecteurs** (écarts §15) : `credential` obligatoire même sans
  authentification, `description` limitée, scripts Painless de pré- et
  post-traitement pour le format de TEI (rerank), réglages de sécurité à
  ouvrir (`only_run_on_ml_node`, `private_ip_enabled`,
  `trusted_connector_endpoints_regex`).
- **Lots et délais** (écarts §13) : `input_docs_processed_step_size`
  plafonné à la limite de TEI ; `read_timeout` de 30 s par défaut, porté à
  300 s.
- **Disponibilité** : si TEI tombe, l'indexation `semantic`, la recherche
  `neural` et le rerank échouent.
- **Inférence par lots hors ligne** (`_batch_predict`) : réservée aux
  modèles distants, mais vérifiée seulement avec SageMaker, Cohere et
  OpenAI ; pas utilisable avec TEI.
- Commun au local et au distant : le champ `semantic` impose de créer
  l'index explicitement et d'attendre l'état `DEPLOYED` (écarts §14).

**Gains des modèles distants :** mêmes modèles que les deux autres moteurs ;
rien à exécuter dans le nœud (ni CUDA, ni mémoire native pour le modèle),
TEI dimensionné à part ; tout modèle servi par TEI, sans conversion ;
rerank en 80 à 160 ms avec TEI sur GPU (écarts §12). **Licence : neutre**
(Apache 2.0).

Synthèse des trois moteurs : §2.4. Pour OpenSearch, l'inférence externe est donc moins nécessaire que pour
Elasticsearch (le GPU local existe) mais plus coûteuse à configurer. Elle se
justifie ici d'abord par l'équité de la comparaison, et parce que le GPU
est sur une autre machine.

Sources (consultées le 2026-12-01) : OpenSearch,
[GPU acceleration](https://docs.opensearch.org/latest/ml-commons-plugin/gpu-acceleration/)
(« ML nodes support … NVIDIA instances with CUDA 11.6, AWS Inferentia »),
[Custom local models](https://docs.opensearch.org/latest/ml-commons-plugin/custom-local-models/)
(TorchScript et ONNX seulement ; embedding, sparse, cross-encoder,
question-réponse),
[Pretrained models](https://docs.opensearch.org/latest/ml-commons-plugin/pretrained-models/),
[Batch predict](https://docs.opensearch.org/latest/ml-commons-plugin/api/model-apis/batch-predict/)
(« Amazon SageMaker, Cohere, and OpenAI are the only verified external
servers »).

### 2.4 Ce que l'inférence externe change pour Solr

Analyse du 2026-12-01. Solr n'a **aucune inférence locale** (ni nœud ML,
ni modèle exécuté dans son processus) : l'appel à un service externe est
sa **seule option native**. Le choix porte donc sur qui appelle TEI : Solr
lui-même (natif) ou l'application (fallback).

**Ce que Solr sait faire :**

- **Embedding** : le module `language-models` (LangChain4j) ne documente
  que quatre classes, toutes distantes : `HuggingFaceEmbeddingModel`,
  `MistralAiEmbeddingModel`, `OpenAiEmbeddingModel` (utilisée ici, vers
  TEI) et `CohereEmbeddingModel`.
- **Rerank par cross-encoder** : absent (écarts §10) ; LTR ou
  late-interaction seulement. Rerank applicatif vers TEI.
- **ONNX en local** : seulement pour la classification de documents
  (OpenNLP, `DocumentCategorizerUpdateProcessorFactory`), pas pour
  l'embedding.
- **Évolution possible** : SOLR-18127, interface `TextToVectorModel`
  découplée de LangChain4j (écarts §13), qui ouvrirait la voie à d'autres
  implémentations, dont locales.
- **GPU** : seulement l'indexation vectorielle (cuVS), inopérante en 10.1
  (écarts §17) ; pas d'inférence.

**Pertinence.** Un vecteur calculé par Solr via TEI est celui que TEI
renvoie ; il n'existe pas d'alternative locale à comparer. Les écarts de
qualité observés viennent de deux limites de Solr, pas de l'appel externe :
l'absence de découpage natif (un vecteur par article, TEI tronque au-delà
de 8 192 tokens ; fallback `solr-chunks`, écarts §5) et l'absence de
cross-encoder natif (rerank applicatif, top 5 identique au rerank natif des
autres moteurs en `bm25_rerank`, écarts §10).

**Risque qualité propre au mode natif** (écarts §13) : si l'appel à TEI
échoue à l'indexation (délai, 422), Solr journalise l'erreur et **indexe le
document sans vecteur**. Le document disparaît de la recherche sémantique
sans erreur côté client.

**Coûts constatés de l'appel natif :**

- **Un document par appel** à l'indexation, sans regroupement (écarts §13).
- **Model store en mémoire**, perdu au redémarrage quand le configset est
  en lecture seule ; l'adaptateur le réenregistre avant chaque usage
  (écarts §16).
- **Deux chemins vers TEI** : Solr par `infer-host` (`dns-infer`),
  l'application par `host.docker.internal`.
- **Requête** : `knn_text_to_vector` documenté comme expérimental ; un
  appel à TEI par requête.
- **Disponibilité** : TEI arrêté, la recherche sémantique échoue et
  l'indexation produit des documents sans vecteur.

**Gains :** mêmes modèles que les deux autres moteurs, sur GPU, sans rien
exécuter dans la JVM de Solr ; configuration simple (un JSON de modèle,
`baseUrl` compatible OpenAI, sans script de pré- ou post-traitement).
**Licence : neutre** (Apache 2.0).

**Synthèse des trois moteurs :**

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Inférence locale possible | oui, CPU seulement | oui, CPU ou GPU (lourd) | non |
| Nos modèles en local | import Eland (utilisé par le passé) | conversion TorchScript ou ONNX, non essayée | impossible |
| Rerank par cross-encoder natif | oui | oui | non (fallback applicatif) |
| Le passage par TEI est | un choix (GPU, équité) | un choix (surtout l'équité) | la seule option native |
| Coût principal de l'appel externe | taille des lots | connecteurs, Painless | un document par appel, échec silencieux, model store en mémoire |
| Pertinence local / distant | identique (mesuré) | non mesuré | sans objet |

Sources (consultées le 2026-12-01) : Solr,
[Text to Vector](https://solr.apache.org/guide/solr/latest/query-guide/text-to-vector.html)
(« Supported Models », quatre classes LangChain4j) ;
[tutoriel OpenNLP](https://solr.apache.org/guide/solr/latest/getting-started/tutorial-opennlp.html)
(modèle ONNX local pour la classification) ;
[discussion dev@solr](https://mail-archive.com/dev@solr.apache.org/msg06564.html)
(modèles HuggingFace via ONNX dans la chaîne d'indexation) ;
[SOLR-18127](https://issues.apache.org/jira/browse/SOLR-18127)
([PR apache/solr#4161](https://github.com/apache/solr/pull/4161), état non
revérifié depuis le 2026-11-30). Aucune page ni aucun ticket trouvé sur un
modèle d'embedding local dans le module `language-models`.

### 2.5 Choix des modèles : raisons, alternatives, coûts d'amélioration

Analyse du 2026-12-01. **Rien n'est planifié** : cette section garde les
raisons des choix, les pistes et leur coût (entrée correspondante dans
[`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md)). **Aucune mesure de pertinence ne
compare les modèles entre eux** : les chiffres ci-dessous sont ceux des
fournisseurs ou de leurs articles, pas des mesures sur nos corpus.

**Raisons des choix actuels :**

- **`bge-reranker-v2-m3`** : choisi pour le prototype parce qu'il fallait un
  cross-encoder **multilingue** pour le français, `.rerank-v1` (Elastic
  Rerank) étant surtout anglais ([`specs-plan-prototype-blog-search.md`](specs-plan-prototype-blog-search.md#6-limitations-connues-à-documenter)
  §6). Apache 2.0, environ 570 M de paramètres. D'abord importé par Eland
  sur le nœud ML, puis servi par TEI (§2.2), et repris pour les trois
  moteurs, en français comme en anglais (règle d'équité).
- **`bge-m3`** : choisi pour sortir l'embedding d'Elasticsearch vers un
  service compatible OpenAI ([`archives/spec-embedding-externe-llamacpp.md`](archives/spec-embedding-externe-llamacpp.md)).
  Multilingue, 8 192 tokens, MIT, servi par llama.cpp et TEI, et surtout
  **symétrique** : pas de préfixe `query:` / `passage:`. C'est décisif ici,
  car ni le service `openai` d'Elasticsearch, ni `OpenAiEmbeddingModel` de
  Solr n'ajoutent de préfixe (les connecteurs OpenSearch le pourraient). Il
  remplaçait `multilingual-e5-small` (384 dimensions, 512 tokens).

**Contraintes pour toute alternative :** GPU de 8 Go partagé avec le LLM
(gemma-3-4b), TEI 1.9.3, requêtes sans préfixe ni instruction.

**Alternatives pour l'embedding :**

| Modèle | Avantage annoncé | Contraintes pour le projet |
|---|---|---|
| `bge-m3` (actuel) | référence de 2024 | — |
| Qwen3-Embedding-0.6B | MTEB multilingue ≈ 64,3 contre 59,6 pour `bge-m3` ; Apache 2.0, 1 024 dimensions, 32 k tokens | **asymétrique** : instruction attendue devant la requête, sinon perte de qualité ; à ajouter dans les trois moteurs (connecteur OpenSearch : simple ; Elasticsearch et Solr : à vérifier). Servi par TEI. |
| EmbeddingGemma-300M | petit (768 dimensions) | classements contradictoires selon les sources ; licence Gemma |
| Qwen3-Embedding-4B / 8B et plus | en tête des classements | ne tiennent pas dans 8 Go à côté du LLM |

Coût d'un changement de modèle d'embedding : **réindexation de tous les
corpus dans les trois moteurs** (environ 1 h 30 à 2 h par corpus pour
Elasticsearch et OpenSearch, 4 à 5 h pour Solr, mesures du lot 6), mesures
d'écart à refaire, instruction de requête à gérer si le modèle est
asymétrique.

**Alternatives pour le rerank :**

| Modèle | Avantage annoncé | Contraintes pour le projet |
|---|---|---|
| `bge-reranker-v2-m3` (actuel) | — | jugé daté face aux suivants |
| Qwen3-Reranker-0.6B / 4B | MIRACL ≈ 76,6 pour le 4B ; Apache 2.0 | **non servi par TEI officiel** (issue #643) : conversion « seq-cls » (prise en charge par TEI à vérifier) ou vLLM ; le 4B ne tient pas à côté du LLM |
| jina-reranker-v3.5 (0,6B) | BEIR 63,2, au niveau d'un 4B (chiffres Jina) | licence à vérifier (modèles Jina récents souvent CC BY-NC) ; architecture « listwise » non servie par TEI |
| mxbai-rerank-large-v2 (1,5B) | BEIR 62,5 ; Apache 2.0 | lourd ; prise en charge par TEI non vérifiée |

Coût d'un changement de reranker : **pas de réindexation**, seul le service
change. C'est la piste la moins coûteuse ; la difficulté est que TEI ne sert
pas les meilleurs candidats en l'état.

**Anglais et ELSER.** Rien n'est mesuré dans le projet. Qu'ELSER, modèle
sparse anglais à expansion lexicale (+18 % de nDCG@10 en moyenne face à BM25
sur BEIR selon Elastic), fasse mieux que `bge-m3`, modèle dense multilingue
généraliste, est plausible mais non vérifié ; aucune comparaison directe
trouvée. Options :

| Option | Effet attendu | Coût et impact |
|---|---|---|
| A. `bge-m3` + hybride (actuel) | le BM25 du mode `hybrid` couvre une partie de l'apport d'ELSER (termes exacts) | aucun |
| B. ELSER pour l'anglais, Elasticsearch seul | qualité ELSER en anglais | inférence de retour sur le nœud ML (CPU ; 110 M de paramètres, supportable) : exception au §2.1 ; licence Platinum ou Enterprise (écarts §18, cas non tranché) ; **hors axe commun** (OpenSearch a son propre sparse, Solr aucun, écarts §17) |
| C. Sparse ouvert multilingue (opensearch-neural-sparse-encoding-multilingual-v1 : nDCG@10 0,575 en anglais, 0,558 en français ; Milco) | expansion lexicale en FR et EN | natif dans OpenSearch ; Elasticsearch par le service `custom` (non essayé) ; **impossible dans Solr** ; réindexation |
| D. Meilleur dense (Qwen3-Embedding-0.6B) | gain multilingue annoncé, anglais compris | voir le coût de l'embedding ci-dessus |

**Pistes, par coût croissant** (non planifiées) : 1) mesurer
`bge-reranker-v2-m3` contre Qwen3-Reranker-0.6B (pas de réindexation) ;
2) mesurer ELSER contre `bge-m3` en anglais, dans Elasticsearch ;
3) mesurer `bge-m3` contre Qwen3-Embedding-0.6B (réindexation). Toutes
supposent les jugements de pertinence du lot 5 (§4.6).

Sources (consultées le 2026-12-01 ; chiffres surtout des fournisseurs) :
comparatifs d'embeddings [Tiger Data](https://www.tigerdata.com/blog/finding-the-best-open-source-embedding-model-for-rag),
[supermemory](https://supermemory.ai/blog/best-open-source-embedding-models-benchmarked-and-ranked/),
[Aight](https://getaight.ai/blog/best-embedding-models/),
[maximem](https://www.maximem.ai/blog/best-embedding-models-2026),
[MMTEB](https://arxiv.org/pdf/2502.13595) ;
rerankers : [jina-reranker-v3.5](https://jina.ai/en-US/news/jina-reranker-v3-5-faster-listwise-reranking-hybrid-attention-self-distillation/),
[Querit-Reranker](https://arxiv.org/html/2606.19037v3) ;
service : [TEI, modèles pris en charge](https://huggingface.co/docs/text-embeddings-inference/supported_models),
[TEI issue #643](https://github.com/huggingface/text-embeddings-inference/issues/643) (Qwen3-Reranker, sans correctif trouvé),
[Qwen3-Reranker-0.6B-seq-cls](https://huggingface.co/tomaarsen/Qwen3-Reranker-0.6B-seq-cls),
[vLLM PR #19260](https://github.com/vllm-project/vllm/pull/19260) ;
ELSER : [benchmarks Elastic](https://www.elastic.co/guide/en/machine-learning/8.11/elser-benchmarks.html),
[comparaison MTEB](https://www.elastic.co/search-labs/blog/elasticsearch-elser-relevance-mteb-comparison) ;
sparse ouvert : [opensearch-neural-sparse-encoding-multilingual-v1](https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-multilingual-v1),
[Milco](https://arxiv.org/html/2510.00671v1).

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

Nouvel outil à côté du prototype : **`themes/search_proxy/`**. Les routes
Elasticsearch du `search_api` existant restent intactes ; le lot 4 n'y fait
que des ajouts (router `/api/proxy/*`, retriever `semantic_rerank`, §4.3).
Schémas par moteur (indexation, recherche, reranking, RAG, services et
modèles) : [`search-multi-backend-schemas.md`](search-multi-backend-schemas.md).

- **Interface `SearchBackend`** (une classe par moteur, en natif) :
  - `setup(profile)` : schéma / mapping, enregistrement des modèles,
    pipelines ;
  - `ingest(docs)` ;
  - `search(mode, query, lang, size, filters)` ;
  - `fetch(ids)` : textes complets pour le RAG ;
  - `indices(pattern)` : index existants (lot 4, liste de la page `/compare`) ;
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
  le chargement des passages passe par `backend.fetch`
  (`themes/search_proxy/rag.py`, `build_passages`). Disponible dans la page
  `/compare` (§4.3), où chaque colonne de résultats a son bouton RAG.
- **Sous-commande CLI `rag`** : lot 8 (§4.7).
- **CLI** : `search-proxy setup|ingest|query|compare --engine es,os,solr --mode …`,
  sortie côte à côte (top-k, scores, latences, marqueurs de fallback).
- **Infra** : `make up-dev-proxy` / `up-prod-proxy` ; `make down`, `ps`,
  `logs` et `stack-reset-all` incluent OpenSearch et Solr. Fichier
  `docker-compose.search-proxy.yml` (profils `opensearch`,
  `solr`), rattaché à `labs-net` et à `dns-infer` pour résoudre `infer-host`,
  `extra_hosts: host.docker.internal:host-gateway`, aucun montage hors projet.
- **Ressources** : Elasticsearch + OpenSearch + Solr simultanés coûtent en RAM ; les
  profils permettent de n'en lancer que deux.
- **Conflit réseau (2026-11-27)** : `labs-net` (172.30.0.0/24) peut
  chevaucher un réseau d'un autre projet sur l'hôte (cas rencontré :
  `wp-platform_default`, 172.30.0.0/16) ; la création de `labs-net` échoue
  alors, ce qui bloque aussi la stack Elasticsearch. Contournement appliqué : supprimer
  le réseau de l'autre projet après l'avoir arrêté. Le conflit reviendra si
  cet autre projet redémarre avant la stack labs ; seul un changement de
  sous-réseau de l'un des deux le règle durablement.

### 4.1 Implémentation (lot 2)

Code : `themes/search_proxy/` — `backends/base.py` (interface, hit normalisé,
`_bulk` commun), `backends/elasticsearch.py`, `backends/opensearch.py`,
`cli.py`, `httpclient.py` (client JSON stdlib, aucune dépendance ajoutée).

- **Modes** : les 5 du prototype (`bm25`, `semantic`, `hybrid`, `bm25_rerank`,
  `hybrid_rerank`), mêmes noms.
- **Adaptateur Elasticsearch** : appelle tels quels les retrievers du prototype
  (`NlpSemanticSearchFactory`) ; aucune requête dupliquée. `setup` renvoie vers
  les cibles make existantes. Seule dépendance Python : `elasticsearch`
  (`themes/search_proxy/requirements.txt`).
- **Adaptateur OpenSearch** :
  - `setup` est idempotent. Il crée :
    - les réglages ml-commons ;
    - les modèles distants `bge-m3` et `bge-reranker-v2-m3` (attente du
      déploiement) ;
    - le pipeline d'ingestion `search-proxy-ingest` : script `rerank-text`
      d'Elasticsearch, plus la copie `body` → `body_semantic` ;
    - le template `crawl-semantic-m3-{lang}-*`, dont le mapping est **dérivé
      des composants Elasticsearch** (mêmes champs, mêmes analyseurs) ;
    - trois search pipelines : RRF, rerank, et RRF + rerank.
  - Requête lexicale : `build_bm25_query` du prototype.
  - Fenêtres RRF et rerank, `rank_constant` : constantes du prototype.
  - Le rerank porte sur `rerank_text`, comme côté Elasticsearch.
- **Hit normalisé** : clés de `_format_hits` du prototype (`id`, `title`,
  `url`, `snippet`, `score`, `publication_date`, `author`) ; le résultat porte
  `engine`, `mode`, `took_ms` (mesuré côté client) et `fallback`.

Usage (depuis la racine du dépôt ; `ES_URL`, `ES_USER`, `ES_PASSWORD`,
`OPENSEARCH_URL` et `INFER_HOST` sont surchargeables) :

```bash
python -m themes.search_proxy setup   --engine os --lang fr
python -m themes.search_proxy ingest  --engine es,os --input data/output-clean/elastic-blog-fr --index crawl-semantic-m3-fr-elastic-blog-fr --batch-size 2
python -m themes.search_proxy query   --engine os --mode hybrid --lang fr --index crawl-semantic-m3-fr-elastic-blog-fr "requête"
python -m themes.search_proxy compare --engine es,os --mode hybrid_rerank --lang fr --index crawl-semantic-m3-fr-elastic-blog-fr --queries-file docs/tests/queries-test.txt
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
  Elasticsearch. Le configset est monté en lecture seule dans le `configSetBaseDir`
  de Solr (`/var/solr/data/configsets/search-proxy`).
- **Model store en mémoire.** Avec un configset partagé en lecture seule,
  Solr garde le model store en mémoire (« switching to use InMemory
  storage ») : le modèle `bge-m3` est perdu au redémarrage de Solr.
  L'adaptateur vérifie et réenregistre le modèle (`solr/models/bge-m3.json`)
  avant chaque ingestion ou recherche sur un core.
- **Une ingestion alimente les deux variantes** (`--engine solr` suffit) :
  `body_vector` par la chaîne native, chunks enfants par l'application, et
  `rerank_text` calculé comme le pipeline Elasticsearch `rerank-text.json`. Les champs
  envoyés sont filtrés (la chaîne `textToVector` ne crée pas de champs).
- **Découpage du fallback** : par phrases, 250 mots au plus, une phrase de
  recouvrement, pour imiter la stratégie `sentence` d'Elasticsearch.
- **BM25** : équivalent exact du `multi_match best_fields` du prototype, par
  une disjonction `maxscore` (`tie: 0`) d'un `edismax` par champ (`title^3`,
  `meta_description^2`, `headings^2`, `body`). Un `edismax` multi-champs
  serait centré sur les termes et classerait autrement (cf.
  [écarts §1](etude-comparative-ecarts-moteurs.md#1-bm25--requête-centrée-sur-les-termes-ou-sur-les-champs)).
- **Hybride** : `/hybrid` (CombinedQuerySearchHandler, RRF,
  `combiner.rrf.k` = `RRF_RANK_CONSTANT`). Il n'y a pas de paramètre de
  fenêtre : chaque sous-requête rend `limit` documents, donc `limit` sert de
  fenêtre RRF (`max(RRF_RANK_WINDOW, size)`) et la CLI tronque à `size`.
- **File de candidats kNN** : `topK = 3 × k` puis troncature à `k`, pour
  examiner autant de candidats qu'Elasticsearch avec `bbq_hnsw` (`num_candidates`
  porté à `k × oversample`, oversample 3). Mesure et explication :
  [écarts §7](etude-comparative-ecarts-moteurs.md).
- **Rerank** : fallback applicatif, appel direct de TEI `/rerank` sur
  `rerank_text` des `rerank_window(size)` premiers documents (même champ et
  même fenêtre qu'Elasticsearch).
- Variables surchargeables : `SOLR_URL`, `INFER_HOST`, `TEI_EMBED_URL`,
  `TEI_RERANK_URL`.

```bash
python -m themes.search_proxy ingest  --engine solr --input data/output-clean/elastic-blog-fr --index crawl-semantic-m3-fr-elastic-blog-fr --batch-size 10
python -m themes.search_proxy compare --engine es,os,solr,solr-chunks --mode hybrid --lang fr --index crawl-semantic-m3-fr-elastic-blog-fr "requête"
```

### 4.3 Implémentation (lot 4 : UI de comparaison et RAG par liste)

Recadrage utilisateur (2026-11-29) : la priorité est de comparer les moteurs
dans l'UI, pas un RAG multi-moteurs en CLI. Décisions : router monté dans le
`search_api` (pas de nouveau service), nouvelle page `/compare` (la page Elasticsearch
`/` reste en l'état), moteurs cochables.

URL (décision du 2026-12-01) : la page de comparaison est servie à la
racine `/` de `search_ui` ; `/compare` redirige vers `/` (liens existants) ;
la page Elasticsearch seule, conservée, passe à `/elasticsearch`. Le reste
de la documentation garde le nom « page `/compare` ».

- **Mode `semantic_rerank`** : le rerank est une option des trois approches
  (bm25, semantic, hybrid). Mode = approche + `_rerank`.
  - Elasticsearch : retriever `semantic_rerank.py` du prototype
    (`text_similarity_reranker` autour de la requête `semantic`, même champ
    `rerank_text` et même fenêtre `rerank_window(size)` que les autres modes
    rerank), enregistré dans `NlpSemanticSearchFactory`. Le `Mode` de
    l'API Elasticsearch (`/api/search`) ne l'expose pas.
  - OpenSearch : requête `neural` (`k = rerank_window(size)`) + search
    pipeline `search-proxy-rerank`.
  - Solr : `knn_text_to_vector` (`topK = 3 × rerank_window(size)`) puis
    rerank TEI applicatif (fallback, comme les autres modes rerank).
- **API** (`themes/semantic_search/rest_api/proxy_router.py`, préfixe
  `/api/proxy`) ; handlers synchrones, exécutés dans le threadpool FastAPI
  (adaptateurs en urllib), une instance d'adaptateur par moteur :

  | Endpoint | Rôle |
  |---|---|
  | `GET /engines` | moteurs et matrice de capacités (badges « fallback ») |
  | `GET /indices?lang=` | index `crawl-semantic-m3-{lang}-*` de chaque moteur ; moteur injoignable → `error` |
  | `POST /search` | `{engine, approach, rerank, query, lang, index, size}` → `{engine, mode, hits, total, took_ms, fallback}` ; erreur moteur → 502 |
  | `POST /rag` | `{engine, query, lang, index, hits, instruction, system_prompt, model, server}` → réponse et citations |

  - **Le RAG part des hits affichés** dans la colonne (les N premiers, N =
    « passages utilisés »), sans relancer la recherche : la réponse
    correspond à la liste visible et évite un second rerank. La page Elasticsearch `/`
    relance la recherche, comme avant.
  - **Index contrôlé** : il doit figurer dans `indices()` du moteur, sinon
    400 (Solr créerait un core pour un nom inconnu).
  - Variables du `search_api` (compose) : `ES_URL` (= `ES_HOST`),
    `OPENSEARCH_URL=http://opensearch:9200`, `SOLR_URL=http://solr:8983/solr`
    (noms de service `labs-net`) ; `TEI_EMBED_URL=http://infer-host:8090` et
    `TEI_RERANK_URL=http://infer-host:8091` pour les fallbacks Solr faits par
    l'application (chunks, rerank) : ils suivent ainsi `make infer-local` /
    `make infer-remote`, comme les moteurs. La CLI, lancée hors `labs-net`,
    garde ses défauts `host.docker.internal` (à surcharger vers l'hôte GPU
    distant, ex. `TEI_EMBED_URL=http://laumou:8090`).
- **Page `/compare`** (guide d'utilisation : [`search-multi-backend-guide.md`](search-multi-backend-guide.md) ;
  `themes/semantic_search/web/templates/compare.html`,
  proxys Flask `/api/proxy/<nom>-proxy`) :
  - deux vues : *Comparer les approches d'un moteur* (un moteur, colonnes
    bm25 / semantic / hybrid) et *Comparer les moteurs sur une approche* (une
    approche, colonnes es / os
    / solr, solr-chunks en option) ; case **Rerank** commune ;
  - index proposés : union des moteurs, ceux qui manquent sont indiqués ;
    une colonne dont le moteur n'a pas l'index ou est injoignable affiche
    l'erreur seule ;
  - en-tête de colonne : latence, total, badge `fallback` (infobulle tirée
    des capacités), recouvrement du top-k avec la 1re colonne ;
  - survol d'un résultat : le même document est surligné dans les autres
    colonnes ;
  - bouton RAG par colonne, réponse affichée en tête de colonne : plusieurs
    réponses se comparent côte à côte.
  - Options RAG, rendu des réponses et du debug : partials partagés avec la
    page `/` (`_rag_options.html`, `_rag_shared.css.html`,
    `_rag_shared.js.html`).
- **Hors lot 4** : filtres et debug de requête dans `/compare`, repris au
  lot 7 (§4.5) ; correspondance sémantique dans `/compare` et sous-commande
  CLI `rag`, devenue le lot 8 (§4.7) ; correspondance sémantique : voir
  [`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md).

### 4.4 Lot 6 (fait le 2026-11-30) : corpus de référence

Objectif (demande du 2026-11-29) : disposer d'un corpus à jour, plus
complet et **strictement identique** dans les trois moteurs, en français et
en anglais. Choix faits le 2026-11-29, réalisation le 2026-11-30 ;
résultats au §5.6.

**Choix faits (2026-11-29)**

- **Blog Elastic** : inchangé (`elastic-blog-fr`, index
  `crawl-semantic-m3-fr-elastic-blog-fr`).
- **franceinfo** : **recrawl complet figé** dans un dossier daté
  (`franceinfo-fr-AAAA-MM`), qui remplace l'ancien corpus (74 356 articles
  crawlés en juin 2026, publiés de 2019 à 2026). Pas d'ajout incrémental ni
  de fenêtre de dates.
- **Rubriques franceinfo** : les 7 actuelles (monde, politique, economie,
  environnement, sports, culture, sciences) plus `societe`, `faits-divers`,
  `sante`, `internet` et `france` ; URL de départ ajoutée pour `economie`,
  qui n'en avait pas. Les cinq rubriques répondent 200 au User-Agent du
  crawler (vérifié le 2026-11-29).
- **Source anglaise : RFI English** (`https://www.rfi.fr/en/`), radio
  publique internationale du groupe France Médias Monde, ligne éditoriale
  proche de franceinfo. `robots.txt` ouvert, 200 au User-Agent du crawler.
  Rubriques : `international`, `france`, `africa`, `culture`, `sport`,
  `environment`, `science-technology`, `business` ; podcasts, vidéos et
  contenus sponsorisés exclus. Sélecteurs relevés : corps
  `.t-content__body`, auteurs `.t-content__authors`, date
  `.m-pub-dates__date time` (attribut `datetime` ISO). Volume inconnu,
  probablement inférieur à franceinfo. Sources non retenues :
  [`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md).
- **Moteurs** : `es`, `os`, `solr` **et `solr-chunks`** (sans lui, la
  comparaison sémantique avec Solr n'est pas équitable, écarts §5).
- **Identité garantie par un contrôle automatique** : nouvelle
  sous-commande `search-proxy check` (étape 3).
- **Index versionnés** : `crawl-semantic-m3-fr-franceinfo-fr-AAAA-MM` et
  `crawl-semantic-m3-en-rfi-en-AAAA-MM` ; ils correspondent aux motifs
  existants, donc `/compare` les liste sans changement. Les anciens index
  franceinfo ne sont supprimés qu'après le contrôle et sur accord explicite.
- **Numérotation** : lot 6, le numéro 5 désignant déjà l'évaluation (hors
  périmètre).

**Étapes** (toutes réalisées)

1. **Configurations de crawl** : mettre à jour
   `crawler/config/crawl-france-info-fr.yml` (URL de départ, règles de
   crawl et d'extraction des nouvelles rubriques, `output_dir` daté) ; créer
   `crawler/config/crawl-rfi-en.yml`. Valider l'extraction par
   `make crawl-test-url` sur quelques articles de chaque site, en vérifiant
   que `shared/post_process/crawler_post_process.py` lit la date RFI
   (analyse de dates pensée pour le français).
2. **Crawl et post-traitement** (plusieurs heures, en arrière-plan) :
   `data/output/{franceinfo-fr,rfi-en}-AAAA-MM`, puis
   `make crawl-post-process` vers `data/output-clean/…-AAAA-MM`. Ce
   dossier nettoyé est le corpus figé : on ne le modifie plus, les quatre
   moteurs ingèrent les mêmes fichiers. Consigner volumes et répartition
   (années, rubriques).
3. **Sous-commande `search-proxy check`** :
   `check --engine es,os,solr,solr-chunks --index … [--input dossier]`
   compare, par moteur, le nombre de documents et l'ensemble des id, entre
   moteurs et avec le dossier source ; liste les id manquants ou en trop ;
   code de sortie 1 en cas d'écart. Nouvelle méthode `ids(index)` de
   `SearchBackend` : scroll trié `_doc` (Elasticsearch, OS), `cursorMark` trié par
   `id` (Solr), documents parents seuls pour `solr-chunks`. Tests pytest de
   la comparaison avec un faux backend.
4. **Ingestion** : `setup --lang en` pour OpenSearch (les templates m3 EN de
   Elasticsearch existent ; le core Solr tire la langue du nom d'index), puis
   `ingest` dans les quatre moteurs, TEI sur le GPU de laumou
   (`make -C llamacpp llamacpp-up`), tailles de lot des écarts §13. Repère :
   environ 2 h pour l'ancien franceinfo dans es/os/solr, `solr-chunks` en
   plus. Puis `check` sur chaque index, et relever l'état des segments de
   chaque moteur (`_cat/segments` Elasticsearch/OS, `/admin/segments` Solr) avec les
   premières mesures : la recherche sémantique en dépend (écarts §7).
   Le champ rubrique `url_path_dir1`
   est déjà dans le schéma Solr (lot 7) : la réingestion le remplit.
5. **Suppression des anciens index franceinfo**, après `check` et accord.
6. **Documentation**, dans le même lot de modifications : résultats (§5.x),
   journal (`etude-comparative-journal.md`), README (corpus disponibles,
   commande `check`).

### 4.5 Implémentation (lot 7 : `/compare` enrichi depuis la page Elasticsearch)

Demande du 2026-11-30, faite le même jour. Trois éléments de la page Elasticsearch `/`
repris dans `/compare`, pour les trois moteurs (les filtres et le debug de
requête, écartés du lot 4, sont réintégrés).

- **Interface commune** (`themes/search_proxy/backends/base.py`) :
  `search(mode, query, lang, index, size, filters=None, window=None,
  debug=False)` et `facets(index)`.
  - `filters` : `{author: [..], section: [..], years: [..]}` ; OU entre les
    valeurs d'une liste, ET entre les listes ; la rubrique est le champ
    `url_path_dir1` (1er segment du chemin d'URL).
  - `window` : documents de la 1re étape soumis au rerank (modes
    `*_rerank`) ; défaut `rerank_window(size)` ; bornes `size` à 100
    (`RERANK_WINDOW_LIMIT`, limite `--max-client-batch-size` de
    `tei-rerank`), sinon `ValueError` → 400.
  - `debug` : `SearchResult.debug`, liste d'étapes `{label, final, request,
    query, took_ms, total, hits}`, même forme que les `debug_steps` du
    prototype Elasticsearch.
- **Filtres appliqués avant la recherche vectorielle** dans les quatre
  moteurs : tableau et pièges dans
  [écarts §21](etude-comparative-ecarts-moteurs.md#21-filtres--pré-filtrage-de-la-recherche-vectorielle).
- **Elasticsearch** : réutilise le prototype ; clé de filtre `section` ajoutée,
  paramètre `window` des retrievers `bm25_rerank`, `semantic_rerank`,
  `hybrid_rerank`. Correctif découvert en route : la jambe sémantique des
  retrievers parents (rerank, RRF) passe de la requête `semantic` à `knn`
  avec `k` explicite, la requête `semantic` limitant le kNN au `size` de la
  requête ([écarts §20](etude-comparative-ecarts-moteurs.md#20-sémantique--fenêtre-réelle-de-la-jambe-sémantique-dans-elasticsearch)).
  Effet aussi sur la page `/` (hybride et rerank), voulu.
- **OpenSearch** : clauses de filtre du prototype dans le `bool` lexical et
  dans le `filter` de `neural` ; fenêtre dans `k` et `size` ; debug : la
  requête et le pipeline.
- **Solr** : `fq` + `preFilter` du kNN (enfants des parents retenus pour
  `solr-chunks`) ; fenêtre dans `limit` et `topK` ; debug : requête JSON,
  `QTime`, puis l'étape de rerank applicatif (TEI) chronométrée. Champ
  `url_path_dir1` ajouté au schéma et à `FIELDS` : il ne sera rempli qu'à
  la réingestion du lot 6.
- **Présélection** : `GET /api/proxy/facets?engine&lang&index` (auteurs et
  rubriques : 50 premières valeurs ; années). Elasticsearch et OpenSearch par
  agrégations (`agg_facets`, `shard_size` 1000, écarts §19), Solr par JSON
  facets sur les documents parents.
- **API** : `POST /api/proxy/search` accepte `filters`, `rerank_window`,
  `debug` (réponse `debug: {steps, filters, rerank_window}`).
- **UI `/compare`** :
  - panneau « Présélection » : auteur, rubrique, année (histogramme) ; les
    valeurs viennent des moteurs cochés qui ont l'index, comptes du premier
    (Elasticsearch de préférence) ; **⚠** sur une valeur dont le compte diffère d'un
    moteur à l'autre (une absence dans une liste tronquée à 50 n'en est
    pas une) ; note de synthèse sous le panneau ;
  - « Documents avant rerank » (vide = formule, affichée) et « Résultats »
    rendus, contrôlés (fenêtre ≥ résultats, ≤ 100) ;
  - case « debug de chaque recherche » : bloc repliable en tête de chaque
    colonne ;
  - **pagination** : « Par page » (n) et « Profondeur » (W documents
    classés, 100 au plus) ; chaque colonne récupère une fois W documents
    (avec rerank : fenêtre ≥ W, défaut `rerank_window(W)`), la page les
    découpe en tranches de n, pagineur commun aux colonnes, « fin de la
    liste classée » à W ; recouvrement et rangs portent sur les W
    documents, le RAG sur les premiers du classement. Choix et
    comparaison des mécanismes natifs :
    [écarts §22](etude-comparative-ecarts-moteurs.md#22-pagination--paginer-un-classement-knn-hybride-ou-reranké) ;
  - sous chaque résultat, son **rang dans les autres colonnes** (« ailleurs ·
    os : 3 · solr : — », — = absent de la liste), en plus du surlignage au
    survol (lot 4) ; libellé court : l'approche ou le moteur selon la vue ;
  - rendu des facettes et du debug partagé avec la page `/`
    (`_search_shared.js.html`, `_search_shared.css.html`).
- **Tests** : `themes/search_proxy/tests/test_search_proxy.py` (bornes de
  la fenêtre, `fq` Solr, pré-filtre des chunks, requête OpenSearch avec
  filtre et fenêtre, jambe sémantique Elasticsearch dense et sparse) : 13 tests.

### 4.6 Lot 5 (planifié, à définir) : évaluation quantitative

Réintégré le 2026-11-30 (l'utilisateur le place dans l'ordre de
réalisation, après les lots 7 et 6) ; il était hors périmètre depuis
l'étude. Objectif : chiffrer la comparaison entre moteurs et entre
approches (nDCG@10, rappel@k), qui reste qualitative sans jugements de
pertinence. Il s'appuie sur le corpus figé du lot 6. Contenu à définir au
lancement : jeu de requêtes (`tests/queries-test.txt` à étendre, FR et EN ;
point de départ : [`tests/requetes-test-semantique.md`](tests/requetes-test-semantique.md),
requêtes au vocabulaire disjoint des documents attendus, pensées pour un
corpus de presse de 75 000 articles),
mode de constitution des jugements (qrels), métriques, outil (sous-commande
CLI ou script). Comparaisons à inclure, pour mesurer l'effet des modèles
servis par TEI sur Elasticsearch (§2.2) : `e5-multi` sur le nœud ML contre
`bge-m3` par TEI (FR) ; `.rerank-v1` contre `bge-reranker-v2-m3` (EN) ;
rerank sur `rerank_text` (titre + meta_description) contre rerank sur le
contenu, en FirstP (titre + début du corps, borné à environ 1 024 tokens)
et en MaxP (meilleur passage), ordre et latence, sur des requêtes dont la
réponse est dans le corps (réintégré le 2026-12-01 : le passage par TEI sur
GPU rend la latence acceptable ; littérature et mesures préalables
ci-dessous ; les trois textes se choisissent à la requête, §4.8). Distinct de la mesure du rappel kNN face à une recherche
exhaustive (fidélité de l'ANN, pas pertinence), toujours en attente dans
[`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md).

**Texte soumis au reranker : littérature** (recherche du 2026-12-01).
Un reranker lit le contenu du document ; aucun travail de référence ne
reranke sur le seul titre + résumé (`rerank_text` est un compromis de
latence de l'époque du CPU). Deux façons de faire tenir un document long
dans la fenêtre du modèle :

- **FirstP** (titre + début du corps) et **MaxP** (meilleur passage) :
  Dai et Callan découpent en passages de 150 mots, MaxP l'emporte sur
  Robust04 et ClueWeb09 ([Dai & Callan, SIGIR 2019](https://arxiv.org/pdf/1905.09217)),
  ordre confirmé sur GOV2 ([Lin et al., ECIR 2021](https://cs.uwaterloo.ca/~jimmylin/publications/978-3-030-72240-1_11.pdf)).
- **FirstP reste une base solide** : aucun modèle de documents longs ne le
  dépasse de plus de 5 % (nDCG, MRR) sur MS MARCO, TREC DL et Robust04, à
  cause d'un **biais de position** de ces jeux (information utile en début
  de document) ; quand elle est plus loin, FirstP s'effondre
  ([Boytsov et al., 2022, « Positional Bias »](https://arxiv.org/html/2207.01262v4)).
- **Sélection de passages avant le cross-encoder** : IDCM, efficacité
  comparable à BERT sur tous les passages, latence divisée par plus de 4
  ([Hofstätter et al., SIGIR 2021](https://arxiv.org/abs/2105.09816)) ;
  KeyB, blocs choisis par BM25 ou modèle appris ([arXiv 2111.09852](https://arxiv.org/pdf/2111.09852)) ;
  état de l'art : [arXiv 2509.07759](https://arxiv.org/pdf/2509.07759).
- **Fournisseurs** : Elasticsearch, `chunk_rescorer` du
  `text_similarity_reranker` (passages notés par BM25 dans un index Lucene
  temporaire, seuls les meilleurs vont au reranker ; gain annoncé pour les
  rerankers qui tronquent, presque nul pour Jina ;
  [doc](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/text-similarity-reranker-retriever),
  [Search Labs](https://www.elastic.co/search-labs/blog/llm-chunking-snippet-extraction)) ;
  Cohere, troncature à `max_tokens_per_doc` (4 096 en v5), découpage
  conseillé côté client, champs structurés en YAML
  ([bonnes pratiques](https://docs.cohere.com/docs/reranking-best-practices)) ;
  `bge-reranker-v2-m3`, fenêtre de 8 192 tokens mais **affiné à 1 024**,
  `max_length=1024` recommandé par les mainteneurs
  ([discussion HF](https://huggingface.co/BAAI/bge-reranker-v2-m3/discussions/9),
  [FlagEmbedding#740](https://github.com/FlagOpen/FlagEmbedding/issues/740)).

Natif par moteur : Elasticsearch `chunk_rescorer` (MaxP par BM25) ;
OpenSearch, `document_fields` concaténés sans sélection ni troncature ;
Solr, rerank applicatif (FirstP par troncature, ou MaxP par les chunks de
`solr-chunks`).

**Mesures préalables** (2026-12-01, TEI `bge-reranker-v2-m3` sur GPU,
une requête par corpus, `--auto-truncate` à 8 192 tokens) :

| Corpus (corps, médiane) | Texte | 30 docs | 100 docs | Top 10 commun avec `rerank_text` (30 / 100) |
|---|---|---|---|---|
| franceinfo (174 mots) | `rerank_text` | 52 ms | 130 ms | — |
| | corps complet | 145 ms | 464 ms | 4/10, 3/10 |
| | titre + 300 mots | 154 ms | 482 ms | 6/10, 5/10 |
| blog Elastic FR (1 853 mots) | `rerank_text` | 46 ms | 127 ms | — |
| | corps complet | 2 491 ms | 8 147 ms | 2/10, 1/10 |
| | titre + 300 mots | 246 ms | 803 ms | 5/10, 3/10 |

Lecture : le texte reranké change fortement le classement ; le corps
complet est trop lent sur des articles longs et dépasse la longueur
d'affinage du modèle. Hypothèse à vérifier par le lot 5 : FirstP suffit pour
la presse (pyramide inversée : franceinfo, RFI), MaxP vaut mieux pour les
articles techniques longs (blog Elastic).

### 4.7 Lot 8 (planifié, non commencé) : sous-commande CLI `rag`

Repoussée au lot 4, érigée en lot spécifique le 2026-11-30.

**Objet** : comparer les **réponses générées**, pas seulement les
classements, en lot et de façon reproductible, sans passer par l'UI. C'est
la version scriptable du bouton RAG de `/compare` : mêmes étapes, même
code, mais sur un jeu de questions entier, pour constituer un corpus de
réponses à comparer ou à évaluer.

**Fonctionnement prévu** : pour chaque question (argument ou
`--queries-file`) et chaque moteur de `--engine es,os,solr`, la
sous-commande enchaîne :

1. recherche dans le mode demandé (`--mode hybrid_rerank`…) ;
2. texte complet des N premiers résultats (`backend.fetch`) ;
3. passages numérotés (`build_passages`, `themes/search_proxy/rag.py`) ;
4. génération par `generate_answer` (`themes/semantic_search/rest_api/rag.py`)
   avec le prompt choisi (`--system-prompt-file docs/tests/rag-test.txt`) ;
5. affichage côte à côte, par moteur, de la réponse, des sources citées et
   des latences.

**Reste à écrire** : la sous-commande dans `themes/search_proxy/cli.py` et
son affichage ; `build_passages` est déjà prêt et testé.

### 4.8 Choix du texte reranké à la requête (fait le 2026-12-01)

Demande du 2026-12-01 : comparer, au moment de la requête, le rerank actuel
et deux variantes issues de la littérature (§4.6). Paramètre commun
`rerank_input` des modes `*_rerank` :

- `title_meta` (**défaut** de l'API, de la CLI et des retrievers ;
  comportement historique) : `rerank_text` = titre + `. ` + meta_description ;
- `firstp` : **FirstP**, titre + `. ` + 500 premiers mots du corps (environ
  800 à 900 tokens, sous la longueur d'affinage de `bge-reranker-v2-m3`) ;
- `maxp` : **MaxP**, meilleur passage du corps, envoyé seul au reranker.

| | `title_meta` | `firstp` | `maxp` |
|---|---|---|---|
| Elasticsearch | `field: rerank_text` | `field: rerank_firstp` (natif) | `field: body` + `chunk_rescorer` (`size` 1, phrases, 250 mots, 1 phrase de recouvrement) (natif) |
| OpenSearch | pipelines `search-proxy-rerank` / `-hybrid-rerank` | pipelines `search-proxy-rerank-firstp` / `-hybrid-rerank-firstp`, `document_fields: ["rerank_firstp"]` (natif) | 1re étape sans pipeline de rerank (`search-proxy-hybrid` pour l'hybride), puis **fallback applicatif** |
| Solr, `solr-chunks` | `rerank_text` (fallback, comme avant) | texte FirstP calculé depuis `body` à la requête (fallback) | **fallback applicatif** |

**Fallback MaxP** (`themes/search_proxy/backends/rerank_input.py`) : il imite
`chunk_rescorer`. Même découpage (`chunk_text`, phrases, 250 mots, 1 phrase de
recouvrement, déjà utilisé par `solr-chunks`), passage choisi par un BM25
Python (k1 1,2, b 0,75, statistiques prises sur les passages du document,
minuscules, mots `\w+`), envoyé seul à TEI `/rerank`. Le résultat est marqué
`fallback`. Capacité `rerank_maxp` : `native` pour Elasticsearch, `fallback`
ailleurs.

**Définition unique de FirstP** : `firstp_text` du même module. Elle sert à
l'ingestion (`search-proxy ingest` ajoute `rerank_firstp` pour Elasticsearch et
OpenSearch), au remplissage des index existants et au fallback Solr.

**Remplissage des index existants** : `search-proxy backfill-firstp --engine
es,os --index …` ajoute le mapping `rerank_firstp` (analyseur de
`rerank_text`), lit `title` et `body` par scroll, puis envoie des **mises à
jour partielles `_bulk` `update`** du seul champ. Pas de `_update_by_query` :
il relance l'inférence des champs `semantic_text`, alors que le Bulk partiel
réutilise les embeddings ([doc Elasticsearch, « Updates and partial
updates »](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/semantic-text-ingestions)).
Vérifié sur OpenSearch : compteur `predict` de `_plugins/_ml/stats` inchangé
pendant le remplissage. Solr : rien à remplir. Pour les nouveaux index
Elasticsearch, `rerank_firstp` est déclaré dans les composants
`crawler-mappings-semantic-m3-{fr,en}.json` (à réinstaller par `PUT
_component_template`) ; pour OpenSearch, dans le template créé par `setup`
(à relancer pour les pipelines FirstP).

**Accès** : API `POST /api/proxy/search`, champ `rerank_input` (repris dans
`debug`) ; CLI `query` / `compare --rerank-input …` ; UI `/compare`, liste
« Texte reranké » à côté de « Documents avant rerank », rappelée dans
l'en-tête de chaque colonne. Les retrievers du prototype
(`bm25_rerank.py`, `semantic_rerank.py`, `hybrid_rerank.py`) prennent
`rerank_input` avec `title_meta` par défaut : la page `/elasticsearch` ne
change pas.

**Défaut de la page de comparaison** (décision du 2026-12-01) : **FirstP**
est présélectionné dans « Texte reranké ». Raison : c'est le seul texte
identique dans les trois moteurs (même fonction `firstp_text`), donc un
écart de classement vient du moteur et non du texte reranké, ce que la page
veut comparer. MaxP, lui, est choisi par Elasticsearch (`chunk_rescorer`)
d'un côté et par l'application de l'autre (fallback OpenSearch et Solr).
Choix fait sans mesure de pertinence, à revoir après le lot 5 (§4.6),
notamment pour le blog Elastic, aux articles longs, où MaxP pourrait
l'emporter. L'API et la CLI gardent `title_meta` par défaut.

**Vérification** (2026-12-01) : 19 tests unitaires (`firstp_text`,
`best_passage`, réglages Elasticsearch, pipelines et fallback OpenSearch,
capacités). Sur un index de test de 10 articles du blog Elastic,
`compare` en `hybrid_rerank` dans les quatre moteurs pour les trois valeurs :
`title_meta` identique partout (3/3) ; `firstp` 3/3 entre Elasticsearch et
Solr, 2/3 avec OpenSearch avant correction du double échappement du
connecteur de rerank (écarts §11), 3/3 après ; `maxp`
identique entre les trois fallbacks, 2/3 avec Elasticsearch (sélection du
passage différente, écarts §11).

Remplissage des index de référence (2026-12-01) :

| Index | Documents | Elasticsearch | OpenSearch |
|---|---|---|---|
| `crawl-semantic-m3-fr-elastic-blog-fr` | 490 | 7 s | 6 s |
| `crawl-semantic-m3-fr-franceinfo-fr-2026-11` | 84 908 | 299 s | 209 s |
| `crawl-semantic-m3-en-rfi-en-2026-11` | 96 945 | 511 s | 335 s |

Quelques minutes par corpus, contre 1 h 30 à 2 h pour une ingestion
complète (§5.6) : les embeddings ne sont pas recalculés. Compteur `predict`
d'OpenSearch : + 13 sur toute la période, autant que les appels de rerank
faits en parallèle (une réindexation en aurait produit des milliers).

API (`/api/proxy/search`, `hybrid_rerank`, top 10, une requête par corpus,
4 moteurs) :

| Corpus | Texte | Latence (Elasticsearch / OpenSearch / `solr` / `solr-chunks`) | Top 10 commun avec Elasticsearch (OS / `solr` / `solr-chunks`) |
|---|---|---|---|
| blog Elastic | `title_meta` | 268 / 394 / 199 / 212 ms | 9 / 7 / 9 |
| | `firstp` | 574 / 716 / 508 / 500 ms | 8 / 5 / 8 |
| | `maxp` | 473 / 481 / 306 / 284 ms | 8 / 6 / 6 |
| franceinfo | `title_meta` | 222 / 690 / 433 / 370 ms | 10 / 10 / 10 |
| | `firstp` | 347 / 260 / 230 / 196 ms | 10 / 10 / 10 |
| | `maxp` | 256 / 216 / 188 / 179 ms | 9 / 9 / 9 |

Dans Elasticsearch, le top 10 FirstP ne partage que 4 documents (blog) et 6
(franceinfo) avec `title_meta`, MaxP 5 et 6 : le texte reranké change
fortement le classement. Valeur invalide : 422. UI `/compare` vérifiée dans
Chromium headless (liste grisée sans rerank, « rerank MaxP sur 30 docs »
dans l'en-tête des colonnes) ; page `/` du prototype inchangée.

Le choix du texte par défaut attend les mesures du lot 5 (§4.6).

### 4.9 Passages sémantiques qui ont motivé le match (fait le 2026-12-01)

Demande du 2026-12-01 : afficher dans `/compare`, derrière une option
désactivée par défaut, le passage sémantique qui a motivé le match, au plus
près. Réintègre la « correspondance sémantique », écartée au lot 4 (§4.3).
Modes concernés : `semantic` et `hybrid`, avec ou sans rerank ; rien en `bm25`
(le match est lexical, l'extrait lexical le montre déjà).

**Étape 1, native : le meilleur chunk** (`_best_chunks` des adaptateurs)

| Moteur | Mécanisme | Statut |
|---|---|---|
| Elasticsearch | surligneur `semantic` déjà présent dans les requêtes du prototype (`HIGHLIGHT_CFG_SEMANTIC`, chunks triés par score) : 1er fragment ; aucune requête de plus | natif |
| OpenSearch | 2e requête : `nested` sur `body_semantic_semantic_info.chunks`, `neural` sur `.embedding`, `score_mode: max`, `inner_hits` de taille 1 ; filtre des `_id` affichés **dans** le `neural` (hors du `nested`, le kNN global en perdait 3 sur 6) | natif |
| `solr-chunks` | 2e requête : `knn_text_to_vector` sur `chunk_vector`, `preFilter` = enfants des hits affichés, `topK` = leur nombre (compté avant), meilleur enfant par parent | natif |
| `solr` | même requête que `solr-chunks` | **indicatif** : le match vient du vecteur de l'article |

Vérifié : en `semantic`, le score du chunk est celui du document dans
OpenSearch et `solr-chunks` (0,7677 / 0,7677 sur le blog, 0,8270 / 0,8270
sur franceinfo). Le surligneur d'Elasticsearch ne donne pas de score.

**Étape 2, applicative : la phrase la plus proche**
(`themes/search_proxy/backends/passages.py`). Le chunk est découpé en
phrases (`split_sentences`, aussi utilisé par `chunk_text`), requête et
phrases sont vectorisées par TEI `bge-m3` (un appel groupé par colonne, lots
de 32), la phrase de plus fort cosinus est retenue. Identique pour les trois
moteurs.

**Sortie** : chaque hit reçoit `semantic_passage = {sentences, best,
similarity, chunk_score, indicative}` ; la réponse donne `passages_ms`,
**hors** `took_ms` (la latence de recherche reste comparable). Capacité
`semantic_passage` : `native` pour Elasticsearch, OpenSearch et `solr-chunks`,
`fallback` pour `solr`. Étape de debug « Passages sémantiques ».

**Accès** : API `POST /api/proxy/search`, champ `passages` (défaut `false`) ;
UI `/compare`, case « Passages sémantiques » (ligne « Affichage ») : sous
chaque résultat, la phrase surlignée entre ses voisines, chunk complet
dépliable, mention « indicatif » pour `solr`. Pas d'option CLI.

**Mesures** (2026-12-01, API, 4 moteurs) : passage présent pour 100 % des
hits des modes concernés, aucun en `bm25`, aucun sans l'option. Coût de
l'option : 200 à 450 ms pour 10 documents, 2,6 à 3,7 s pour une profondeur
de 100 (environ 1 000 phrases à vectoriser). UI vérifiée dans Chromium
headless.

**Nuance** : en `hybrid`, un document peut venir de la seule jambe BM25 ; son
passage est alors le chunk sémantiquement le plus proche, pas forcément celui
qui l'a fait entrer dans la liste.

Écarts entre moteurs : [écarts §23](etude-comparative-ecarts-moteurs.md#23-passage-qui-a-motivé-le-match).

### 4.10 Historique des requêtes (fait le 2026-12-02)

Demande du 2026-12-02 : mémoriser des requêtes et les reproposer dans le
champ de saisie. Commun à la page de comparaison `/` et à la page
`/elasticsearch`, qui partagent un seul historique.

- **Mémoriser** : bouton « + » à droite du champ de requête. La requête
  (espaces normalisés) est ajoutée en fin de fichier ; déjà présente, elle
  n'est pas ajoutée une seconde fois et garde sa place.
- **Proposer** : dès que le champ a le focus, une liste de 5 lignes visibles
  (défilement au-delà) affiche les requêtes dans l'ordre chronologique
  inverse de leur ajout. Un clic met la requête dans le champ sans lancer la
  recherche ; le « − » en bout de ligne la supprime. La liste se ferme à la
  perte du focus, sur Échap et à la soumission.
  Le champ porte `autocomplete="off"` : la saisie automatique du navigateur
  se superposait à cette liste ; l'historique de référence est le fichier.
- **Filtrer** : pendant la saisie, la liste est filtrée par expression
  régulière, sans casse ni accents (texte saisi et requêtes repliés par
  `normalize("NFD")` sans diacritiques). Une saisie qui n'est pas une
  expression valide (`c++`) est cherchée telle quelle.
- **Stockage** : fichier texte, une requête par ligne,
  `data/search-history.txt` (variable `SEARCH_HISTORY_FILE`), lu et écrit
  par le Flask `search_ui` (`themes/semantic_search/web/search_bp.py`) ;
  `GET` / `POST` / `DELETE /api/search-history` (corps `{"query": …}`),
  réponse `{"queries": […]}` dans l'ordre d'affichage. Le service
  `search_ui` monte `./data` pour que le fichier persiste hors du mode dev.
- **Client** : `web/templates/_query_history.{css,js}.html`, inclus par les
  deux pages (`initQueryHistory(queryInput)`).

Pas d'écart entre moteurs : fonctionnalité d'interface seulement.

## 5. Lots
## 5. Lots

| Lot | Contenu | Statut |
|---|---|---|
| 0 | Ce document d'étude | **fait** (2026-11-27) |
| 1 | POC de faisabilité native, go/no-go par brique (§5.1) | **fait** (2026-11-27) |
| 2 | Interface `SearchBackend` + adaptateurs Elasticsearch et OpenSearch + CLI `query` / `compare` | **fait** (2026-11-27), §4.1 et §5.2 |
| 3 | Adaptateur Solr 10.1 (+ fallbacks déclarés) | **fait** (2026-11-27), §4.2 et §5.3 |
| 4 | UI de comparaison multi-moteurs (`/compare`), mode `semantic_rerank`, RAG par liste de résultats | **fait** (2026-11-29), §4.3 et §5.4 ; la sous-commande CLI `rag` est devenue le lot 8 |
| 7 | `/compare` enrichi : présélection auteur / rubrique / année, rerank paramétrable (fenêtre et top n), debug par recherche | **fait** (2026-11-30), §4.5 et §5.5 ; champ rubrique Solr rempli à la réingestion du lot 6 |
| 6 | Corpus de référence identique dans les trois moteurs : franceinfo recrawlé et élargi, RFI English, contrôle `search-proxy check` | **fait** (2026-11-30), §4.4 et §5.6 ; ancien index franceinfo supprimé |
| 5 | Évaluation quantitative (qrels, nDCG@10, rappel@k) | **planifié, prochain**, contenu à définir (réintégré le 2026-11-30), §4.6 |
| 8 | Sous-commande CLI `rag` : réponses RAG des moteurs comparées en lot | **planifié, 4ᵉ** (2026-11-30), §4.7 |
| — | Choix du texte reranké à la requête : titre + meta, FirstP, MaxP | **fait** (2026-12-01), §4.8 |
| — | Passages sémantiques qui ont motivé le match (option de `/compare`) | **fait** (2026-12-01), §4.9 |
| — | Page de comparaison à la racine `/`, page Elasticsearch à `/elasticsearch` | **fait** (2026-12-01), §4.3 |

Les lots restants sont listés dans leur **ordre de réalisation** (décidé le
2026-11-30) : 7, 6, 5, 8. Les numéros sont conservés pour les références
existantes.

**Prochaine étape :** lot 5 (§4.6), puis 8 ; lancement à la demande de
l'utilisateur. Les pistes encore en attente (phase
d'optimisation, rappel kNN) sont dans [`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md).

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
    `title + body`. Pour aligner les scores avec Elasticsearch, reranker sur un champ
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

Rejouer le POC (TEI 8090/8091, OpenSearch sur 9201 avec OpenSearch Dashboards sur
5602, Solr sur 8983) :

```bash
(cd llamacpp && docker compose --profile llamacpp up -d tei-embed tei-rerank)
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

| Mode | Elasticsearch (ms) | OpenSearch (ms) | Recouvrement top 5 |
|---|---|---|---|
| bm25 | 83 | 38 | 4/5 |
| semantic | 32 | 58 | **1/5** |
| hybrid | 89 | 237 | 3/5 |
| bm25_rerank | 7 260 | 5 898 | 4/5 |
| hybrid_rerank | 4 915 | 5 508 | 5/5 |

Les latences sont mesurées côté client, sur une seule requête : elles sont
indicatives. Au moment de cette mesure, les deux rerankers tournaient sur CPU
(Eland dans Elasticsearch, TEI pour OpenSearch). Depuis le 2026-11-29, Elasticsearch appelle aussi
TEI (voir [`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md) §10).

Constats (analyse détaillée des écarts : [`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md)) :

- **Sémantique pur : 1/5 malgré le même modèle.** Ce n'est pas un problème
  de `k` : le classement OpenSearch est identique de k=5 à k=200. Les scores
  sont très serrés (0,79 à 0,81 dans les deux moteurs), et deux différences
  de configuration suffisent à les réordonner :
  - le découpage : `sentence` / 250 mots / 1 phrase de recouvrement côté Elasticsearch,
    `fixed_token_length` 250 / 10 % côté OpenSearch, qui n'a pas de découpage
    par phrase ;
  - la quantification `bbq_hnsw` côté Elasticsearch, absente du mapping OpenSearch.

  Les isoler est un candidat naturel pour l'évaluation (lot 5, §4.6).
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
- **TEI GPU, mémoire :** avec `TEI_MAX_BATCH_TOKENS=262144` (`llamacpp/.env`),
  TEI regroupe trop de tokens pour une carte de 8 Go. Il plante en CUDA OOM
  dès que les lots `_bulk` sont gros, que l'appelant soit OpenSearch ou Elasticsearch.
  Contournement : `--batch-size 2` pour OpenSearch, `1` pour Elasticsearch. Correctif
  durable : baisser cette valeur pour un GPU local de 8 Go. Elle n'a pas été
  modifiée, car elle relève de la configuration de l'utilisateur.
- **Ingestion sur CPU :** TEI met plusieurs minutes pour 10 articles. Sur CPU,
  indexer le corpus n'est pas réaliste ; utiliser le mode indexation GPU
  (overlay `docker-compose.embed-gpu.yml`).

### 5.3 Résultats du lot 3

Même corpus (490 articles) et même requête qu'au §5.2, top 5. Le core Solr
`crawl-semantic-m3-fr-elastic-blog-fr` contient 490 documents et 3 645 chunks
enfants. Mesure faite après l'alignement de la requête BM25 de Solr et la
purge des documents supprimés de l'index Elasticsearch
(`_forcemerge?only_expunge_deletes=true`). TEI `bge-m3` sur GPU pendant
l'ingestion, sur CPU pendant la mesure ; rerankers sur CPU.

| Mode | Elasticsearch (ms) | OS (ms) | `solr` (ms) | `solr-chunks` (ms) | Recouvrement avec Elasticsearch : OS / `solr` / `solr-chunks` |
|---|---|---|---|---|---|
| bm25 | 9 | 21 | 8 | 8 | 5/5 · 5/5 · 5/5 |
| semantic | 114 | 151 | 254 | 123 | 1/5 · 3/5 · 1/5 |
| hybrid | 254 | 351 | 333 | 382 | 3/5 · 2/5 · 4/5 |
| bm25_rerank | 30 | 4 479 | 4 576 | 4 877 | 5/5 · 5/5 · 5/5 |
| hybrid_rerank | 637 | 5 562 | 5 365 | 5 536 | 5/5 · 4/5 · 5/5 |

Une seule requête, latences côté client : résultats indicatifs. Les latences
Elasticsearch de rerank, très basses, sont celles d'une requête rejouée (7,9 s au
premier passage) et restent à vérifier.

Les causes de chaque écart, les solutions essayées et ce qui reste
impossible sont consignés dans
[`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md), qui fait
autorité sur ce sujet. Le récit daté des problèmes, écarts et contournements,
lot par lot, est tenu dans
[`etude-comparative-journal.md`](etude-comparative-journal.md).

### 5.4 Résultats du lot 4

Même corpus et même requête qu'au §5.2, via `/api/proxy/search` : les 4
moteurs × 6 modes répondent (24 combinaisons). Le RAG par colonne fonctionne
pour `es`, `os` et `solr` (llama.cpp `gemma-3-4b-it`, 3 passages, 6 à 10 s).

Nouveau mode `semantic_rerank`, top 5 (CLI `compare`) : recouvrement avec
Elasticsearch de 2/5 (OS) et 1/5 (Solr), contre 5/5 en `hybrid_rerank`. Le reranker
est le même ; l'écart vient du pool de candidats sémantique, qui ne se
recouvre qu'à 12/20 (OS) et 8/20 (Solr) avec Elasticsearch. Analyse :
[écarts §10](etude-comparative-ecarts-moteurs.md#10-rerank--pas-de-cross-encoder-dans-solr).
Biais découvert au lot 7 : le reranker Elasticsearch ne recevait alors que `size`
candidats, et la jambe sémantique de l'hybride Elasticsearch `size` documents
([écarts §20](etude-comparative-ecarts-moteurs.md#20-sémantique--fenêtre-réelle-de-la-jambe-sémantique-dans-elasticsearch)) ;
ces recouvrements sont à remesurer.

Latence observée dans la page : trois colonnes Solr rerankées en parallèle
prennent 7 à 20 s, car les appels TEI `/rerank` (CPU) se sérialisent.

**Corpus `franceinfo-fr`** (2026-11-29) : `data/output-clean/franceinfo-fr`
(74 356 articles) ingéré dans OpenSearch et Solr sous
`crawl-semantic-m3-fr-franceinfo-fr`, TEI `bge-m3` sur le GPU distant
(`make infer-remote`, mode indexation), les deux ingestions en parallèle :
OpenSearch en 24 min (`--batch-size 5`), Solr en 58 min (`--batch-size 10`,
74 356 parents et 99 992 chunks enfants). L'index Elasticsearch du même nom, plus
ancien (73 756 documents), a été réingéré depuis le même dossier
(`ingest --engine es --batch-size 5`, environ 33 min) : 74 356 documents
dans les trois moteurs, mêmes totaux BM25 (9 347 sur « réforme des
retraites manifestation ») et même top 5 au rang près.

### 5.5 Résultats du lot 7

Index `crawl-semantic-m3-fr-franceinfo-fr` (74 356 articles), via
`/api/proxy/search`, 2026-11-30 :

- **Présélection** : 4 moteurs × 6 modes, 10 résultats, **tous conformes au
  filtre**, pour un auteur de 25 articles, l'année 2019 (1 463 articles),
  et un auteur + deux années ; le sémantique rend 10 résultats même pour
  25 articles admis, preuve du pré-filtrage. Les rubriques donnent 0 dans
  Solr tant que le core n'est pas réingéré (lot 6).
- **Présélection, valeurs** : auteurs (50) et années (8) identiques dans
  Elasticsearch, OpenSearch et Solr après le correctif `shard_size` (écarts §19) ;
  rubriques ⚠ (Solr à 0) dans l'UI.
- **Fenêtre de rerank** (« grève dans les transports », 10 résultats) :
  fenêtre 10 → 60, top 10 commun de 1/10 à 3/10 selon le moteur et le mode,
  dans les trois moteurs (avant correctif Elasticsearch : 10/10 en `semantic_rerank`,
  le reranker Elasticsearch ne recevant que 10 candidats). Latences 40 à 300 ms ;
  fenêtre < résultats → 400, > 100 → 422.
- **Debug** : Elasticsearch 1 à 3 étapes (étapes isolées du prototype), OpenSearch 1
  étape (requête + pipeline), Solr 1 ou 2 étapes (requête, puis rerank TEI
  applicatif chronométré).
- **Pagination** (`hybrid` + rerank, profondeur 30, 10 par page, es/os/solr) :
  les 3 pages mises bout à bout reproduisent exactement la liste d'un
  appel direct de 30 documents, sans doublon ; rangs « ailleurs » au-delà
  de 10 affichés.
- **Non-régression** : page `/` (6 modes, facettes, filtre année, debug),
  CLI `compare` (`hybrid_rerank`, top 5 Elasticsearch/OS/Solr 5/5), tests pytest
  (13).

### 5.6 Résultats du lot 6

Crawl et post-traitement du 2026-11-30 (Elastic Open Crawler 1.0.0,
limite de 100 000 URL par site atteinte pour les deux sites) :

| | franceinfo (`franceinfo-fr-2026-11`) | RFI English (`rfi-en-2026-11`) |
|---|---|---|
| Durée du crawl | 3 h 22 | 2 h 56 |
| Pages écrites | 96 238 (+ 161 perdues, nom de fichier trop long) | 96 953 |
| Articles retenus (`data/output-clean/`) | **84 908** | **96 945** |
| Écartées faute de corps | 11 330 (listes, pages vidéo sans `.c-body`) | 8 |
| Sans auteur | 63 | 73 766 (76 %) |
| Années | 2022 à 2026 : 99 % (2026 : 34 450) | 2021 à 2026 : 81 % ; 2010 à 2020 : 19 % |
| Rubriques | 12, de monde (17 810) à sciences (710) | sports 42 304, international-news 23 889, france 10 888, africa 7 876, business-and-tech 6 354, international 2 840, culture 1 949, environment 553, sans rubrique 240 |

Le corpus RFI est déséquilibré (44 % de sport) et peu signé ; la
comparaison entre moteurs n'en souffre pas, les quatre recevant les mêmes
documents. Problèmes rencontrés et corrections : journal de l'étude
(`etude-comparative-journal.md`, entrées infra du 2026-11-30 : nom de
fichier trop long, elastic/crawler#579 ; post-traitement).

**Ingestion** (`search-proxy ingest`, lots de 5 pour Elasticsearch et OpenSearch,
10 pour Solr, TEI sur le GPU de laumou, trois moteurs en parallèle) :
de 1 h 30 à 2 h pour Elasticsearch et OpenSearch par corpus, de 4 à 5 h pour Solr
(vectorisation des chunks en plus). Aucune erreur. Ordres de grandeur :
les ingestions se partageaient le GPU de TEI.

**Contrôle d'identité** (`check --engine es,os,solr,solr-chunks --input
…`) : **identique** dans les quatre moteurs et avec la source, pour les
deux index (84 908 et 96 945 id). Les facettes de `/compare` (50 auteurs,
12 rubriques, 16 années pour franceinfo) sont identiques dans les trois
moteurs ; la rubrique est désormais remplie dans Solr.

**Index et segments** après ingestion, sans fusion forcée (1 shard) :

| Index | Moteur | Documents Lucene (articles + chunks) | Segments | Taille |
|---|---|---|---|---|
| franceinfo | Elasticsearch | 232 565 | 17 | 660 Mo |
| franceinfo | OpenSearch | 230 590 | 24 | 1,6 Go |
| franceinfo | Solr | 233 325 | 18 | 2,7 Go |
| RFI | Elasticsearch | 359 100 | 25 | 1 024 Mo |
| RFI | OpenSearch | 352 640 | 24 | 2,8 Go |
| RFI | Solr | 357 309 | 15 | 4,1 Go |

Les écarts de taille et de nombre de chunks sont analysés dans les écarts
§5 (découpage) et §6 (quantification). Le nombre de segments compte pour
la recherche sémantique (écarts §7) : les mesures des lots suivants
doivent relever l'état des segments au moment de la mesure.

**Ancien corpus** : l'index `crawl-semantic-m3-fr-franceinfo-fr` (74 356
articles de juin 2026), sur lequel portent les résultats des lots 4 et 7
(§5.4, §5.5), a été supprimé des trois moteurs le 2026-11-30, après le
contrôle et sur accord. Son corpus source `data/output-clean/franceinfo-fr`
reste sur disque.

## 6. Vérification prévue

- Lot 1 : `themes/search_proxy/poc/poc-{solr,opensearch}.sh`, idempotents,
  sortie PASS/FAIL (7 PASS Solr, 8 PASS OpenSearch le 2026-11-27).
- Lot 2 (fait) : les 5 modes × 2 moteurs sur `elastic-blog-fr` (§5.2) ;
  `compare --queries-file` et `fetch` vérifiés.
- Lot 3 (fait) : les 5 modes × 4 moteurs (`es`, `os`, `solr`,
  `solr-chunks`) sur `elastic-blog-fr` (§5.3), `fetch` Solr vérifié.
- Lot 4 (fait) : `/api/proxy/*` sur les 4 moteurs × 6 modes, contrôle d'index
  (400), RAG sur `solr` ; page `/compare` pilotée par un scénario jsdom
  contre la stack (deux vues, rerank, recouvrement, survol, RAG sur deux
  colonnes) et non-régression de la page `/` (recherche 5 modes et RAG) ;
  `compare --mode semantic_rerank`.
- Tests pytest sans moteur (hit normalisé, matrice de capacités, modes,
  passages RAG) : `python -m pytest themes/search_proxy/tests`.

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
