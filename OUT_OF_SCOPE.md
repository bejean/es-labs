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
    `mark_lexical` (`_analyze`) et détection de langue y sont propres à ES.
    Un nouvel outil `themes/search_proxy/` est créé à côté ; le prototype ES
    reste intact.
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
- **Évaluation quantitative (qrels, nDCG@10, recall)** — *reste hors périmètre* (lot 5 de l'étude).
  - Raison : déjà déclarée hors v1 pour le prototype ; non confirmée pour
    `search_proxy`. Sans elle, la comparaison entre moteurs reste
    qualitative. À réintégrer uniquement sur accord explicite.
- **Choix du moteur dans une UI (UI dédiée à `search_proxy`)** — *repoussé* (2026-11-27).
  - Contexte : l'UI de recherche (`search_ui`, :5001) ne parle qu'au
    `search_api`, propre à ES ; OpenSearch n'est joignable que par la CLI
    `python -m themes.search_proxy`. Option envisagée : une petite UI
    `search_proxy` (sélection des moteurs, résultats côte à côte par mode,
    latence, recouvrement), sans toucher au `search_api`.
  - Raison : « pas maintenant » (utilisateur). Aucun lot de la spec ne la
    prévoit ; à placer avant ou après le lot 3 (Solr) le moment venu.
- **Rappel kNN des trois moteurs face à une recherche exhaustive** — *en attente* (2026-11-27).
  - Contexte : après l'alignement de la file de candidats kNN de Solr
    (`topK = 3 × k`, cf. §7 de
    [`docs/search-proxy-ecarts-moteurs.md`](docs/search-proxy-ecarts-moteurs.md)),
    seul Solr a une mesure de rappel contre un calcul exact
    (`themes/search_proxy/poc/knn-recall-solr.py`). L'écart sémantique entre
    moteurs n'est connu que par recouvrement avec l'ES, qui mélange découpage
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
    - ES : `script_score` + `cosineSimilarity` dans une requête `nested`
      (`score_mode: max`) sur les chunks de `semantic_text` ;
    - OpenSearch : `script_score` avec le script `knn_score`
      (`cosinesimil`) dans une requête `nested` (max) sur les chunks du
      champ `semantic` ;
    - Solr : `vectorSimilarity(...)` sur les chunks remontée au parent par
      `{!parent score=max}` (`solr-chunks`), fonction directe sur
      `body_vector` (`solr`).
  - À vérifier avant de coder : accès en script au sous-champ vectoriel de
    `semantic_text` et lecture des floats d'origine ou des vecteurs bbq par
    `cosineSimilarity` (ES) ; score exact sur les sous-champs internes du
    type `semantic` (OpenSearch). Repli : calcul exhaustif en Python sur les
    vecteurs relus depuis chaque moteur, comme le script Solr actuel.
  - Protocole :
    - même vecteur de requête partout, calculé une fois par TEI et envoyé
      brut (pas de texte → vecteur côté moteur) ;
    - rappel@5 et rappel@10, sur les 10 requêtes de `knn-recall-solr.py` puis
      sur `docs/queries-test.txt` ;
    - courbe du rappel selon la file de candidats (`num_candidates` ES,
      `ef_search` OpenSearch, `topK` Solr) à 1 × k, 3 × k, 10 × k et 100 ;
    - nombre de segments noté à chaque mesure ; mesure avant et après fusion
      en un segment (`forcemerge` / `optimize`).
  - Livrable prévu : `themes/search_proxy/poc/knn-recall.py` (généralise le
    script Solr) ou sous-commande `recall` du CLI ; résultats aux §5 et §7
    de la base des écarts.
  - Raison de l'attente : « on met cela en attente » (utilisateur). Distinct
    de l'évaluation quantitative du lot 5 (pas de jugements de pertinence :
    on mesure la fidélité de l'ANN, pas la pertinence), mais à reconfirmer
    au moment de le lancer.
