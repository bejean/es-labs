# Journal de l'étude comparative Elasticsearch / OpenSearch / Solr

> Journal de bord des lots `search_proxy` et de l'infrastructure qui les
> sert. Il sert de matière première à l'étude comparative et aux articles de
> blog. Règle de tenue consignée dans `CLAUDE.md`.

## Ce qui va où (aucun doublon)

| Sujet | Où il est décrit | Dans ce journal |
|---|---|---|
| Écart de comportement entre moteurs, y compris son contournement et son implémentation | [`search-proxy-ecarts-moteurs.md`](search-proxy-ecarts-moteurs.md), qui fait autorité | une ligne datée : titre + lien §n |
| Problème qui ne tient pas aux moteurs (infra, outillage, environnement) et sa résolution | **ici uniquement** | entrée complète |
| Architecture, lots, résultats chiffrés | [`specs-search-multi-backend.md`](specs-search-multi-backend.md) | rien |

Un sujet traité ailleurs n'est jamais résumé ici : le lien suffit. Si une
entrée d'infra révèle un écart entre moteurs, l'écart part dans le document
des écarts et l'entrée y renvoie.

## Points d'attention pour les articles

Sujets à traiter dans les articles, repérés au fil des lots. Une ligne par
sujet ; l'analyse est dans le document indiqué.

| Point d'attention | Où |
|---|---|
| La recherche sémantique des moteurs Lucene (ES, Solr) dépend du cycle de vie des segments (file kNN par segment, fusions), à la différence de faiss (OpenSearch, `ef_search` fixe par segment) ; comment c'est traité | [écarts §7](search-proxy-ecarts-moteurs.md#7-sémantique--hnsw-approximatif-et-segmentation-de-lindex-lucene), [synthèse](search-proxy-ecarts-moteurs.md#pistes-pour-la-synthèse) |
| Nœuds ML de l'ES limités au CPU en auto-hébergé : inférence sortie du cluster (TEI) | [écarts §12](search-proxy-ecarts-moteurs.md#12-rerank--latence-de-les) |
| Solr sans découpage en chunks ni cross-encoder : code applicatif (`solr-chunks`, rerank) | [écarts §5](search-proxy-ecarts-moteurs.md#5-sémantique--découpage-en-chunks), [§10](search-proxy-ecarts-moteurs.md#10-rerank--pas-de-cross-encoder-dans-solr) |
| La même intention « N candidats sémantiques pour l'étape suivante » s'écrit différemment dans chaque moteur, et la requête `semantic` de l'ES la masque | [écarts §20](search-proxy-ecarts-moteurs.md#20-sémantique--fenêtre-réelle-de-la-jambe-sémantique-dans-les) |
| **Brouillon d'article** : paginer des résultats rerankés, hybrides ou kNN — fenêtre fixe (ES, OpenSearch) contre fenêtre élargie (Solr ReRank), solution « récupérer une fois, paginer dans l'application », sources | [écarts §22](search-proxy-ecarts-moteurs.md#22-pagination--paginer-un-classement-knn-hybride-ou-reranké) |
| Filtrer avant le kNN, pas après : un piège par moteur | [écarts §21](search-proxy-ecarts-moteurs.md#21-filtres--pré-filtrage-de-la-recherche-vectorielle) |
| Licence ES pour le sémantique, le rerank et l'inférence externe | [écarts §18](search-proxy-ecarts-moteurs.md#18-licence-elasticsearch) |

## Chronologie

Plus récent en haut. Type : **écart** (renvoi) ou **infra** (entrée
complète ci-dessous).

| Date | Lot | Sujet | Type | Où |
|---|---|---|---|---|
| 2026-11-30 | 7 | Pagination d'un classement kNN, hybride ou reranké : mécanismes natifs divergents ; liste figée paginée dans l'UI | écart | [écarts §22](search-proxy-ecarts-moteurs.md#22-pagination--paginer-un-classement-knn-hybride-ou-reranké) |
| 2026-11-30 | 7 | ES : la requête `semantic` limite le kNN au `size` de la requête (rerank et RRF privés de candidats) ; passage à `knn` | écart | [écarts §20](search-proxy-ecarts-moteurs.md#20-sémantique--fenêtre-réelle-de-la-jambe-sémantique-dans-les) |
| 2026-11-30 | 7 | Pré-filtrage de la recherche vectorielle : syntaxe et pièges par moteur ; défaut ES du reranker sans candidat | écart | [écarts §21](search-proxy-ecarts-moteurs.md#21-filtres--pré-filtrage-de-la-recherche-vectorielle) |
| 2026-11-30 | 7 | Comptes `terms` d'OpenSearch approximatifs sur un seul shard | écart | [écarts §19](search-proxy-ecarts-moteurs.md#19-facettes--comptes-terms-approximatifs-dans-opensearch) |
| 2026-11-30 | — | Réglages GPU de la stack IA choisis selon la carte de l'hôte (profils GPU) | infra | [ci-dessous](#2026-11-30--réglages-gpu-choisis-selon-la-carte-de-lhôte) |
| 2026-11-30 | — | Stack IA réduite à llama.cpp (retrait d'ollama et de vLLM, `ollama/` → `llamacpp/`) | infra | [ci-dessous](#2026-11-30--stack-ia-réduite-à-llamacpp) |
| 2026-11-30 | — | Tests Python impossibles sur le poste (pas de venv, paquet `elasticsearch` masqué) | infra | [ci-dessous](#2026-11-30--tests-python-impossibles-sur-le-poste) |
| 2026-11-29 | 4 | `tei-rerank` limité à 32 textes par appel (fenêtres de rerank > 32 en 422) | écart | [écarts §12](search-proxy-ecarts-moteurs.md#12-rerank--latence-de-les) |
| 2026-11-29 | 4 | Rerank ES ≈ 100× plus lent : nœuds ML sur CPU seulement, passage par TEI externe | écart | [écarts §12](search-proxy-ecarts-moteurs.md#12-rerank--latence-de-les) |
| 2026-11-29 | 4 | Licence ES d'essai, échéance 2026-12-27 ; GPU réservé au service managé | écart | [écarts §18](search-proxy-ecarts-moteurs.md#18-licence-elasticsearch) |
| 2026-11-29 | — | Image TEI GPU incompatible avec la carte de laumou | infra | [ci-dessous](#2026-11-29--image-tei-gpu-incompatible-avec-laumou) |
| 2026-11-29 | — | Mode tout-GPU llama.cpp + TEI sur une carte de 16 Go | infra | [ci-dessous](#2026-11-29--mode-tout-gpu-llamacpp--tei-sur-16-go) |
| 2026-11-29 | — | Modèle llama.cpp introuvable, téléchargement en faux succès | infra | [ci-dessous](#2026-11-29--modèle-llamacpp-introuvable-téléchargement-en-faux-succès) |
| 2026-11-29 | 4 | `semantic_rerank` : le rerank ne réaligne pas le sémantique | écart | [écarts §10](search-proxy-ecarts-moteurs.md#10-rerank--pas-de-cross-encoder-dans-solr) |
| 2026-11-29 | 4 | Fallbacks Solr de `search_api` toujours dirigés vers le TEI local | infra | [ci-dessous](#2026-11-29--fallbacks-solr-de-search_api-dirigés-vers-le-tei-local) |
| 2026-11-27 | 3 | Pas de découpage en chunks dans Solr : variante `solr-chunks` | écart | [écarts §5](search-proxy-ecarts-moteurs.md#5-sémantique--découpage-en-chunks) |
| 2026-11-27 | 3 | Pas de cross-encoder dans Solr : rerank applicatif | écart | [écarts §10](search-proxy-ecarts-moteurs.md#10-rerank--pas-de-cross-encoder-dans-solr) |
| 2026-11-27 | 3 | HNSW approximatif et cycle de vie des segments Lucene (vs faiss), file kNN Solr alignée | écart | [écarts §7](search-proxy-ecarts-moteurs.md#7-sémantique--hnsw-approximatif-et-segmentation-de-lindex-lucene) |
| 2026-11-27 | 3 | Model store Solr perdu au redémarrage et autres pièges Solr | écart | [écarts §16](search-proxy-ecarts-moteurs.md#16-configuration--solr-et-le-module-language-models) |
| 2026-11-27 | 3 | Score RRF faux dans Solr | écart | [écarts §9](search-proxy-ecarts-moteurs.md#9-hybride--score-rrf-faux-dans-solr) |
| 2026-11-27 | 2 | BM25 : combinaison des champs, documents supprimés, scores ×2,2 | écart | [écarts §1 à §3](search-proxy-ecarts-moteurs.md#1-bm25--requête-centrée-sur-les-termes-ou-sur-les-champs) |
| 2026-11-27 | 2 | Connecteurs OpenSearch, création d'index `semantic` | écart | [écarts §14, §15](search-proxy-ecarts-moteurs.md#14-ingestion--création-dindex-opensearch) |
| 2026-11-27 | 1-2 | Coût des appels d'inférence à l'ingestion | écart | [écarts §13](search-proxy-ecarts-moteurs.md#13-ingestion--coût-des-appels-dinférence) |

## Entrées infra

Modèle :

```markdown
### AAAA-MM-JJ — Titre court
- **Constat** : symptôme, mesure ou message d'erreur.
- **Cause** : vérifiée ou supposée (le dire).
- **Résolution** : ce qui a été fait.
- **Implémentation** : fichiers, cibles make, réglages.
```

### 2026-11-30 — Réglages GPU choisis selon la carte de l'hôte
- **Constat** : l'image TEI GPU, la taille de lot TEI et le mode tout-GPU
  dépendent de la carte (8 Go Turing sur le poste, 16 Go Blackwell sur
  laumou) mais vivaient dans le `.env` de chaque machine, réglé à la main ;
  une erreur de recopie avait déjà cassé laumou (entrée du 2026-11-29).
- **Résolution** : un profil versionné par type de carte, choisi par le
  Makefile d'après `nvidia-smi` (capacité de calcul + VRAM) ; le `.env` de
  la machine garde la priorité pour une surcharge ponctuelle ; pas de
  profil pour la carte → arrêt explicite. Le `.env`, désormais identique
  pour toutes les machines, est de nouveau envoyé par `push-to-remote`
  (exclusion du 2026-11-29 levée).
- **Implémentation** : `llamacpp/gpu-profiles/cc7.5-8g.env`,
  `cc12.0-16g.env` ; `llamacpp/Makefile` (`GPU_DETECTED`, `GPU_PROFILE`,
  `--env-file <profil> --env-file .env`, cibles `gpu-info` et
  `gpu-profile-check`) ; `llamacpp/.env.example`, `llamacpp/README.md`.

### 2026-11-30 — Stack IA réduite à llama.cpp
- **Constat** : la stack IA proposait trois moteurs de génération exclusifs
  (profils `ollama`, `vllm`, `llamacpp`). Seul llama.cpp servait le RAG
  (gemma-3-4b) ; ollama n'est qu'une surcouche de llama.cpp ; vLLM ne tient
  ni sur la carte de 8 Go du poste ni de façon utile sur les 16 Go de laumou.
- **Résolution** : ollama et vLLM retirés de la stack et du code RAG
  (sélecteur de serveurs : llama.cpp + API distantes) ; dossier `ollama/`
  renommé `llamacpp/` ; cible distante de `push-to-remote` renommée
  `REMOTE_HOST` / `REMOTE_USER` / `REMOTE_DEST` (`~/llamacpp`). Sans
  `LLAMACPP_SERVERS`, le serveur « Défaut (env) » est dérivé de
  `LLM_BASE_URL` comme serveur llama.cpp.
- **Implémentation** : `llamacpp/docker-compose.yml` (profil unique
  `llamacpp`), `llamacpp/Makefile`, `llamacpp/.env.example`,
  `scripts/start-vllm.sh` supprimé ; `themes/semantic_search/rest_api/rag.py`
  (plus de `OLLAMA_SERVERS` / `VLLM_SERVERS`, ni de dimensionnement
  `num_ctx`), templates `_rag_options.html` / `_rag_shared.js.html` ;
  `Makefile`, `docker-compose.yml`, `.env.example` racine. Volumes
  `eslabs-ollama-models`, `eslabs-open-webui-{ollama,vllm}-data`,
  `eslabs-vllm-{models,hf-cache}` laissés en place, à supprimer à la main.

### 2026-11-30 — Tests Python impossibles sur le poste
- **Constat** : `python3 -m venv` échoue (`ensurepip` absent, paquet
  `python3.13-venv` non installé) ; lancé depuis la racine du dépôt,
  `import elasticsearch` trouve le dossier `elasticsearch/` du projet
  (paquet d'espace de noms) au lieu du client Python.
- **Résolution** : tests pytest et appels Python lancés dans le conteneur
  `search_api` (dépôt monté dans `/app`, dépendances installées) ; `pytest`
  y est installé à la main (`pip install pytest`), perdu à la recréation du
  conteneur.
- **Implémentation** : `docker exec eslabs-search-api sh -c 'cd /app &&
  python -m pytest -q themes/search_proxy/tests'`.

### 2026-11-29 — Image TEI GPU incompatible avec laumou
- **Constat** : `tei-embed` et `tei-rerank` ne démarrent pas sur laumou :
  « Runtime compute cap 120 is not compatible with compile time compute
  cap 75 ».
- **Cause** : vérifiée. L'image `turing-1.9` (compute capability 7.5, carte
  8 Go du poste) avait été recopiée sur laumou (RTX 5060 Ti, Blackwell,
  12.0) avec le `.env` par `push-to-remote`.
- **Résolution** : `TEI_IMAGE_GPU=…:120-1.9` dans le `.env` de laumou ; le
  `.env` n'est plus envoyé (chaque machine garde le sien) ; aperçu de ce que
  le push écraserait.
- **Implémentation** : `llamacpp/Makefile` (`push-to-remote --exclude=.env`,
  cible `diff-remote` ; rsync marque un envoi par `<`).

### 2026-11-29 — Mode tout-GPU llama.cpp + TEI sur 16 Go
- **Constat** : sur laumou, alterner mode indexation (TEI sur GPU) et mode
  recherche (LLM sur GPU) est inutile : gemma-3-4b et les deux TEI tiennent
  ensemble.
- **Résolution** : `LLAMACPP_TEI_GPU=1` fait lancer par `make llamacpp-up`
  llama.cpp, `tei-embed` et `tei-rerank` sur le GPU ;
  `TEI_MAX_BATCH_TOKENS ≤ 65536` pour partager la carte.
- **Implémentation** : `llamacpp/Makefile`,
  `llamacpp/docker-compose.embed-gpu.yml` (bloc GPU `tei-rerank`),
  `llamacpp/.env.example`, `llamacpp/README.md`.

### 2026-11-29 — Modèle llama.cpp introuvable, téléchargement en faux succès
- **Constat** : « model file not found » au démarrage de llama.cpp ;
  `llamacpp-pull` affichait « download complete » après un 404.
- **Cause** : vérifiée. Dépôt Hugging Face inexistant dans le `.env`
  (`Gemma3/gemma-3-4b-it-Q4_K_M`) ; le script, lancé par `bash script.sh`,
  ignorait le `-e` du shebang.
- **Résolution** : dépôt `ggml-org/gemma-3-4b-it-GGUF` ; échec explicite du
  script.
- **Implémentation** : `llamacpp/scripts/download-llamacpp.sh`
  (`set -euo pipefail`), `.env`.

### 2026-11-29 — Fallbacks Solr de `search_api` dirigés vers le TEI local
- **Constat** : avec l'inférence basculée sur laumou, le rerank et
  l'embedding faits par l'application pour Solr appelaient encore le TEI de
  l'hôte local.
- **Résolution** : passer par l'alias `infer-host`, comme les endpoints ES
  et les connecteurs OpenSearch.
- **Implémentation** : `docker-compose.yml`, service `search_api` :
  `TEI_EMBED_URL` / `TEI_RERANK_URL` = `http://infer-host:809x`.
