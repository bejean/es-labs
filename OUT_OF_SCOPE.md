# Hors périmètre

Registre des tâches, fonctionnalités ou idées **écartées** lors de l'élaboration
d'un plan (cf. règle globale `documentation-sync`). Chaque entrée : ce qui a été
écarté, la raison, la date et le contexte. Consulter ce fichier avant de
planifier un nouveau lot ; ne jamais réintroduire silencieusement un élément
écarté.

## Sélection explicite de l'index (2026-07-02)

- **Entrée « Tous les index »** dans le sélecteur — *écartée*.
  - Raison : hors périmètre demandé. Le besoin est de choisir **un** index
    concret pour charger ses facettes plein-index et interroger cet index seul.
    Une entrée « Tous » impliquerait des facettes cross-index et une requête
    multi-cible côté UI, non demandées.
  - Contexte : plan « Sélection explicite de l'index dans l'interface de
    recherche ». La cible multi-index reste disponible côté **API directe**
    (`index` omis ⇒ patterns `CRAWL_INDEX_*` joints), mais l'UI n'expose pas
    cette option.

## Préfixes des modèles d'embedding asymétriques (2026-11-26)

- **Gestion des préfixes `query: ` / `passage: ` par le projet** (application, pipeline ou option Eland) — *écartée*.
  - Raison : inutile pour les modèles en service. L'endpoint `e5-multi` utilise le modèle intégré `.multilingual-e5-small`, dont Elasticsearch applique lui-même les préfixes (`prefix_strings` : `search` → `query: `, `ingest` → `passage: `) ; BGE-M3 (endpoint externe `bge-m3`) et ELSER n'en ont pas ; les rerankers n'en ont pas besoin.
  - Contexte : analyse des préfixes menée pour l'article « Recherche vectorielle avec Solr, Elasticsearch et OpenSearch : les bases » (eolya.fr). À reprendre si un modèle asymétrique (e5, par exemple) est importé par Eland (options `--ingest-prefix` et `--search-prefix` d'`eland_import_hub_model`, que le service `eland` du `docker-compose.yml` ne passe pas) ou servi en externe (TEI, llama.cpp) : sans préfixes, la qualité se dégrade sans erreur visible.

## Outil de test multi-moteurs `search_proxy` (2026-11-27)

Contexte : étude d'un outil de test recherche vectorielle / sémantique / RAG
utilisant Elasticsearch, OpenSearch et Solr 10.1 avec leurs fonctionnalités
natives (cf. [`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md)).

- **Refactor multi-moteurs du `search_api` existant** (`themes/semantic_search`) — *écarté*.
  - Raison : trop intrusif. Highlight sémantique, facettes, mode debug,
    `mark_lexical` (`_analyze`) et détection de langue y sont propres à Elasticsearch.
    Un nouvel outil `themes/search_proxy/` est créé à côté ; le prototype Elasticsearch
    reste intact (le lot 4 n'y fait que des ajouts : router `/api/proxy/*`,
    retriever `semantic_rerank`, page `/compare`).
- **Inférence « externe » (embeddings, fusion, rerank calculés en Python)** — *écartée*.
  - Raison : choix utilisateur de rester au plus près de l'offre native de
    chaque moteur. Le fallback applicatif reste possible, uniquement déclaré
    brique par brique quand un moteur n'a pas l'équivalent natif.
- **Sparse / ELSER dans l'axe de comparaison commun** — *écarté*.
  - Raison : Solr 10.1 n'a pas d'équivalent natif. L'axe commun est dense
    `bge-m3` + BM25 + RRF.
- **Indexation vectorielle GPU (cuVS) sous Solr** — *écartée*.
  - Raison : cuVS ne fonctionne pas en Solr 10.1 (pas de build cuVS-lucene
    compatible Lucene 10.4) ; il faudrait rester en 10.0.x.
- **Évaluation quantitative (qrels, nDCG@10, recall)** — *réintégrée* le 2026-11-30 comme lot 5, 3ᵉ dans l'ordre de réalisation ([`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md) §4.6).
- **Sous-commande CLI `search-proxy rag`** — *réintégrée* le 2026-11-30 comme lot 8, 4ᵉ dans l'ordre de réalisation ([`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md) §4.7).
- **Correspondance sémantique dans `/compare`** — *réintégrée* le 2026-12-01 : option « Passages sémantiques », dans les trois moteurs ([`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md) §4.9).
- **Rappel kNN des trois moteurs face à une recherche exhaustive** — *en attente* (2026-11-27).
  - Contexte : après l'alignement de la file de candidats kNN de Solr
    (`topK = 3 × k`, cf. §7 de
    [`docs/etude-comparative-ecarts-moteurs.md`](docs/etude-comparative-ecarts-moteurs.md)),
    seul Solr a une mesure de rappel contre un calcul exact
    (`themes/search_proxy/poc/knn-recall-solr.py`). L'écart sémantique entre
    moteurs n'est connu que par recouvrement avec Elasticsearch, qui mélange découpage
    et approximation.
  - Objectif : ventiler l'écart sémantique entre moteurs en deux causes,
    **le découpage** (chunks propres à chaque moteur) et **l'approximation
    HNSW** (graphe, quantification bbq, segmentation, file de candidats).
  - Méthode, deux mesures :
    1. *Rappel de l'ANN* : pour chaque moteur, top-k HNSW face au top-k
       exhaustif du même moteur (mêmes données, même vecteur de requête).
    2. *Écart lié aux données* : top-k exhaustifs des moteurs comparés entre
       eux ; sans approximation, l'écart restant vient du découpage et du
       score « meilleur chunk ».
  - Recherche exacte native envisagée :
    - Elasticsearch : `script_score` + `cosineSimilarity` dans une requête `nested`
      (`score_mode: max`) sur les chunks de `semantic_text` ;
    - OpenSearch : `script_score` avec le script `knn_score`
      (`cosinesimil`) dans une requête `nested` (max) sur les chunks du
      champ `semantic` ;
    - Solr : `vectorSimilarity(...)` sur les chunks remontée au parent par
      `{!parent score=max}` (`solr-chunks`), fonction directe sur
      `body_vector` (`solr`).
  - À vérifier avant de coder : accès en script au sous-champ vectoriel de
    `semantic_text` et lecture des floats d'origine ou des vecteurs bbq par
    `cosineSimilarity` (Elasticsearch) ; score exact sur les sous-champs internes du
    type `semantic` (OpenSearch). Repli : calcul exhaustif en Python sur les
    vecteurs relus depuis chaque moteur, comme le script Solr actuel.
  - Protocole :
    - même vecteur de requête partout, calculé une fois par TEI et envoyé
      brut (pas de texte → vecteur côté moteur) ;
    - rappel@5 et rappel@10, sur les 10 requêtes de `knn-recall-solr.py` puis
      sur `docs/tests/queries-test.txt` ;
    - courbe du rappel selon la file de candidats (`num_candidates` Elasticsearch,
      `ef_search` OpenSearch, `topK` Solr) à 1 × k, 3 × k, 10 × k et 100 ;
    - nombre de segments noté à chaque mesure ; mesure avant et après fusion
      en un segment (`forcemerge` / `optimize`).
  - Livrable prévu : `themes/search_proxy/poc/knn-recall.py` (généralise le
    script Solr) ou sous-commande `recall` du CLI ; résultats aux §5 et §7
    de la base des écarts.
  - Raison de l'attente : « on met cela en attente » (utilisateur). Distinct
    de l'évaluation quantitative du lot 5 (planifié ; pas de jugements de pertinence :
    on mesure la fidélité de l'ANN, pas la pertinence), mais à reconfirmer
    au moment de le lancer.

## Phase d'optimisation de la pertinence des modes de recherche (2026-11-28)

Contexte : en comparant les 5 modes de l'UI de recherche (`bm25`,
`bm25_rerank`, `semantic`, `hybrid`, `hybrid_rerank`), `hybrid_rerank` est
jugé a priori le plus précis. Le rappel vient de `hybrid` (fusion RRF de
BM25 et du vectoriel), la précision en tête du cross-encoder
`bge-reranker-v2-m3`. Ce jugement repose sur un raisonnement, pas sur une
mesure. Les limites ci-dessous sont mises de côté pour une future phase
d'optimisation (demande utilisateur : « mémorise les limites … afin de
travailler ces points dans une phase d'optimisation du projet »).
Configuration de référence : `docs/specs-plan-prototype-blog-search.md` §3
(modes `bm25_rerank` et `hybrid_rerank`).

- **Fenêtre du reranker** — *à optimiser*.
  - Constat : le reranker ne voit que `rerank_window(size) = min(100,
    max(20, size × 3))` candidats (30 pour `size = 10`), le pool RRF de
    `hybrid_rerank` valant `max(50, rerank_window(size))`. Un bon document
    classé au-delà par la première étape n'est jamais promu : le rappel de
    `hybrid_rerank` est plafonné par celui de `hybrid` sur cette fenêtre.
  - Pistes : mesurer le rappel de `hybrid` à 30, 50 et 100 candidats ;
    arbitrer taille de fenêtre et latence (le plafond de 100 reste sous la
    limite serveur Elasticsearch de 30 s avec `rerank_text`, pas forcément avec un
    texte plus long).
- **Requêtes à terme exact** (nom de paramètre, version, code d'erreur) —
  *à optimiser*.
  - Constat : `bm25` seul y est souvent aussi bon ; le vectoriel et le
    rerank ajoutent de la latence pour peu de gain, et peuvent diluer le
    terme exact.
  - Pistes : détecter ces requêtes (guillemets, tokens techniques) et
    privilégier le lexical, ou pondérer la fusion selon le type de requête.
- **Latence de `hybrid_rerank`** — *à optimiser*.
  - Constat : c'est le mode le plus lent (BM25 + vectoriel + fusion +
    cross-encoder). Toute piste ci-dessus qui allonge le texte reranké ou la
    fenêtre l'aggrave.
  - Pistes : mesurer la latence par étape (mode debug de l'UI), budget
    cible par mode.
- **Pas de mesure de pertinence** — *prérequis de la phase*.
  - Constat : sans jugements de pertinence, aucun de ces arbitrages ne peut
    être chiffré. L'évaluation quantitative (nDCG@10, rappel@k sur
    `docs/tests/queries-test.txt`) est hors v1 (spec §10) ; côté `search_proxy`,
    elle est planifiée (lot 5, spec multi-moteurs §4.6) et sert de
    prérequis à cette phase. La mesure du rappel kNN face à
    une recherche exhaustive (section précédente) ne la remplace pas : elle
    mesure la fidélité de l'ANN, pas la pertinence.
- **Références** (relevé du 2026-11-28) — appuient `hybrid_rerank` comme
  configuration de référence, sans le démontrer en général ; les chiffres
  favorables viennent surtout d'éditeurs, sur leurs propres données.
  - En faveur :
    - Microsoft, [Azure AI Search: Outperforming vector search with hybrid
      retrieval and ranking capabilities](https://techcommunity.microsoft.com/t5/azure-ai-foundry-blog/azure-ai-search-outperforming-vector-search-with-hybrid/ba-p/3929167)
      (2023) : nDCG@3 sur un jeu client, mots-clés 40,6, vectoriel 43,8,
      hybride 48,4, hybride + rerank des 50 premiers 60,1.
    - Anthropic, [Introducing Contextual Retrieval](https://www.anthropic.com/engineering/contextual-retrieval)
      (2024) : échecs de récupération (top 20 chunks) −49 % avec
      embeddings + BM25, −67 % avec un rerank en plus.
    - Elastic, [Improving information retrieval in the Elastic Stack: Hybrid
      retrieval](https://www.elastic.co/search-labs/blog/improving-information-retrieval-elastic-stack-hybrid) :
      RRF +18 % de nDCG@10 face à BM25 seul ; une combinaison pondérée
      fait mieux en moyenne mais moins régulièrement, poids propre au modèle.
    - Elastic, [Semantic reranking with retrievers](https://search-labs.elastic.co/search-labs/blog/semantic-reranking-with-retrievers)
      et [Elastic Rerank model introduction](https://www.elastic.co/search-labs/blog/elastic-rerank-model-introduction) :
      schéma type RRF hybride puis `text_similarity_reranker`.
    - Thakur et al., [BEIR](https://arxiv.org/abs/2104.08663) (NeurIPS
      2021, académique) : rerank cross-encoder sur BM25 = meilleurs
      résultats sans entraînement sur le domaine, au prix de la latence ; le
      dense fait souvent moins bien que BM25 hors domaine.
  - Nuances, à prendre en compte pour la fenêtre du reranker :
    - Jacob et al., [Drowning in Documents: Consequences of Scaling Reranker
      Inference](https://arxiv.org/abs/2411.11767) (SIGIR 2025, ReNeuIR) :
      au-delà d'un certain nombre de documents relus, les cross-encoders
      dégradent la qualité (« phantom hits », documents sans rapport notés
      haut).
    - Elastic, [Jina reranker candidate pool size](https://www.elastic.co/search-labs/blog/jina-reranker-candidate-pool-size) :
      après une recherche sémantique, gain maximal vers 20 candidats, 200
      candidats font en moyenne pire que sans reranker ; après BM25, 100
      candidats réduisent les erreurs d'environ 21 %. Mesures faites avec le
      reranker Jina, transposition à `bge-reranker-v2-m3` à vérifier.

## Corpus de référence, lot 6 (2026-11-29)

Contexte : planification du lot 6 de `search_proxy` (corpus à jour,
identique dans les trois moteurs ; choix retenus dans
[`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md) §4.4).

- **France 24 English comme source anglaise** — *écartée*.
  - Raison : le pare-feu de France Médias Monde répond 403 « Access denied »
    aux clients automatisés, alors que le `robots.txt` autorise tout. Pas de
    contournement du blocage.
- **BBC News, The Guardian, NPR, DW, Euronews** — *non retenues* au profit de
  RFI English.
  - Raison : BBC, `robots.txt` très restrictif et HTML plus variable ;
    Guardian, l'API Content (clé développeur) imposerait un chemin
    d'ingestion différent du crawler, donc un format moins homogène ; NPR,
    DW, Euronews, lignes éditoriales plus éloignées de franceinfo. AP News
    bloque (403).
- **Corpus RFI bilingue parallèle (RFI FR + RFI EN)** — *écarté* (idée).
  - Raison : non demandé ; le corpus FR reste franceinfo. À reprendre si
    l'étude veut comparer FR et EN à source égale.
- **Mise à jour incrémentale de franceinfo, ou fenêtre de dates** —
  *écartées* au profit d'un recrawl complet figé.
  - Raison : un corpus daté et figé est reproductible ; l'incrémental
    mélange deux dates de crawl, la fenêtre perd la profondeur historique.

## Changement des modèles d'embedding, de rerank et sparse anglais (2026-12-01)

- **Remplacer `bge-m3`, `bge-reranker-v2-m3`, ou ajouter un sparse type ELSER
  pour l'anglais** — *écarté pour l'instant* (rien à implémenter à ce stade).
  - Raison : aucune mesure de pertinence ne permet de choisir ; les gains
    annoncés viennent surtout des fournisseurs. Les jugements du lot 5
    (spec multi-moteurs §4.6) sont un prérequis.
  - Contexte : analyse des raisons des choix actuels, des alternatives
    (Qwen3-Embedding-0.6B, Qwen3-Reranker-0.6B, ELSER, sparse multilingue
    ouvert…), de leurs coûts (réindexation, service TEI, licence, GPU de
    8 Go) et des pistes par coût croissant :
    [`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md)
    §2.5, qui fait autorité. Un modèle asymétrique (Qwen3-Embedding) relève
    aussi de l'entrée « Préfixes des modèles d'embedding asymétriques »
    ci-dessus.

## Pages `/opensearch` et `/solr` équivalentes à `/elasticsearch` (2026-12-01)

- **Pages de recherche mono-moteur pour OpenSearch et Solr**, sur le modèle
  de `/elasticsearch` (modes en colonnes, facettes, debug, RAG) —
  *repoussé* (« pour plus tard », plan demandé mais pas d'implémentation).
  - Raison : peu de valeur ajoutée immédiate ; la vue « les approches d'un
    moteur » de la page de comparaison `/` couvre déjà ce besoin pour chaque
    moteur, sauf l'affichage simultané d'un mode avec et sans rerank (la case
    Rerank vaut pour toutes les colonnes).
  - Contexte : `/elasticsearch` n'utilise pas `/api/proxy/*` mais l'API
    d'origine du prototype (`/api/search`, `/api/facets`, `/api/indices`,
    `/api/rag`, `/api/mark-semantic` de `search_router.py`, via les relais
    Flask `/api/*-proxy`) ; `/api/proxy/*` couvre déjà presque tout. Écarts
    à combler : facette « Web site » (`url_host`) absente des adaptateurs ;
    RAG par colonne à partir des hits affichés (la page Elasticsearch relance
    la recherche) ; passages sémantiques (spec §4.9) au lieu de
    `/api/mark-semantic` ; badges `fallback`.
  - Plan proposé (effort ½ à 1 jour) :
    - **Variante A (recommandée)** : gabarit générique `engine.html` dérivé de
      `index.html`, branché sur `/api/proxy/*` et paramétré par moteur ;
      routes `/opensearch`, `/solr` (et `/solr-chunks` ou sélecteur de
      variante) ; colonnes cochables des 5 modes plus `semantic_rerank` ;
      options de `/compare` (texte reranké, documents avant rerank,
      profondeur) ; présélection, debug, passages, RAG par colonne via les
      partials existants ; liens croisés entre les pages ; doc (spec §4.10,
      tableau des lots, guide, README, écarts éventuels) ; vérification
      Chromium headless (blog, franceinfo) et classements identiques à `/`
      pour un même moteur et un même mode. `/elasticsearch` reste inchangée
      (décision du 2026-12-01 de la garder) ; risque : ~400 lignes de JS
      dupliquées avec `index.html`.
    - **Variante B** : le même gabarit sert aussi `/elasticsearch`, qui
      bascule sur `/api/proxy/*`, et `index.html` est retiré. Plus de
      duplication, mais la page Elasticsearch change (RAG par colonne,
      passages sémantiques au lieu des correspondances actuelles, facette
      « Web site » à ajouter).

## Montée Elasticsearch 9.4.1 → 9.5.x (repoussé 2026-12-02)

- **Montée de version maintenant** — *repoussée au début du lot 5
  (évaluation nDCG)*, en une étape dédiée, pour que toutes les mesures de
  référence soient prises sur une seule version : 9.4.latest (correctifs
  seuls) ou 9.5.7 si sa version de Lucene (non vérifiée) rejoint celle
  d'OpenSearch 3.10 (10.6.0 ; Elasticsearch 9.4.1 : 10.4.0, cf. écarts §7).
  - Raison : apports 9.5 quasi sans effet sur le périmètre (corpus texte,
    inférence via TEI, pas d'ES|QL ni d'EIS) ; la montée rendrait caducs les
    mesures et les lectures de code faites en 9.4.1 dans
    `docs/etude-comparative-ecarts-moteurs.md` ; pas de nouvel essai de
    licence pour une version mineure (un par majeure, écarts §18).
  - Correctifs 9.5.x utiles en principe : #155099 (déjà en 9.4.5, contourné
    dans `_rerank_search`, écarts §21) ; #161156 (surlignage des champs
    d'inférence alimentés par `copy_to`, notre cas, mais aucun défaut
    observé, écarts §23), #162532, #165645 — rétroportage en 9.4.x à
    vérifier. À vérifier aussi : plafond de retrievers imbriqués (#154814)
    face à `text_similarity_reranker` ⊃ `rrf`.
- **Fonctions 9.5 écartées** : champ `semantic` multimodal
  (jina-embeddings-v5-omni via EIS : inférence hors TEI, contraire à la
  spec §2.1, corpus sans images) ; mode d'index `vectordb_document` et
  auto-calibration DiskBBQ (technical preview, Enterprise, pensés pour de
  gros volumes ; piste d'article éventuelle pour l'écart §6) ; `FUSE` GA
  (pas d'ES|QL) ; tâche EMBEDDING OpenAI (le `text_embedding` actuel
  suffit).
  - Contexte : question « intérêt d'intégrer Elasticsearch 9.5 à ce stade »,
    à partir d'un résumé des notes de version 9.5.0–9.5.7 (notes 9.5.1,
    9.5.2 et 9.4.5 non lues).
