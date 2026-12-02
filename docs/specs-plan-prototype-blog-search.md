# Prototype de recherche Elasticsearch — blog Elastic FR/EN

> **Rôle** : spec et plan vivant du prototype `themes/semantic_search` : API
> `search_api` et page `/elasticsearch` (Elasticsearch seul). L'outil
> multi-moteurs (page `/`, routes `/api/proxy/*`) a sa propre spec :
> [`specs-search-multi-backend.md`](specs-search-multi-backend.md). Spec
> d'origine (mai 2026) :
> [`archives/spec-prototype-blog-search.md`](archives/spec-prototype-blog-search.md).
> **Stack** : Elasticsearch **9.4.1** mono-nœud (tous rôles) ; modèles natifs
> (ELSER, e5) sur le nœud ML, modèles externes servis par TEI (bge-m3,
> bge-reranker-v2-m3).

## 1. Objectif

Comparer 5 stratégies de recherche (§3) sur des corpus crawlés bilingues FR/EN
(blog Elastic, puis presse : franceinfo, RFI), et générer une réponse RAG à
partir de chaque liste de résultats. Une API et une page de comparaison côte à
côte.

## Statut et avancement

> Document vivant : mis à jour après **chaque demande traitée**
> (cf. règle mémoire projet `feedback-spec-plan-update`).
>
> Dernière mise à jour : 2026-12-02 — remise au propre des §1 à §8 pour
> décrire l'état réel (modes, modèles, index, cibles make). L'historique
> détaillé est dans « Avancement » et dans git.
>
> **Priorité des dettes `followups-out-of-scope`** : les items archivés
> comme « hors périmètre » sont **différés par défaut, non prioritaires** ;
> on ne les traite que lorsqu'un point devient **critique pour faire avancer
> un plan** (décision explicite). Exemple : le déblocage serveur de
> `bm25_rerank` FR ci-dessous a été traité en exception car critique.

### Avancement

> Les entrées datées décrivent l'état à leur date. Depuis : cibles et index
> `blog-*` renommés en `crawl-*` (2026-06-14, variables `CRAWL_INDEX_*` le
> 2026-07-02), rerankers passés sur TEI (2026-11-29), Ollama et vLLM retirés au
> profit de llama.cpp (2026-11-30). L'état courant est décrit aux §2 à §8.

- Mode `bm25` (FR/EN) : **livré** — `themes/semantic_search/modules/nlp_semantic_search/bm25.py` (`multi_match` sur `title^3, meta_description^2, headings^2, body`).
- Mode `semantic` : **livré** — `semantic.py` (requête `semantic` sur `body_semantic` ; la requête est vectorisée par l'endpoint du `semantic_text` de l'index : ELSER sur `crawl-semantic-en-*`, e5 sur `crawl-semantic-fr-*`, bge-m3 sur `crawl-semantic-m3-*`).
- Mode `hybrid` (RRF) : **livré** — `hybrid.py` (`retriever.rrf` BM25 + jambe sémantique, `rank_window_size=max(50, size)`, `rank_constant=60` ; jambe sémantique en `knn` sur les index denses depuis le 2026-11-30, cf. entrée dédiée).
- Mode `bm25_rerank` EN : **livré** — `bm25_rerank.py` (`text_similarity_reranker`, `inference_id=rerank-en`, `rank_window_size=rerank_window(size)=min(100, max(20, size×3))`). La fenêtre **sur-échantillonne** la taille demandée (facteur ×3, plancher 20, plafond 100) pour que le cross-encoder puisse **promouvoir** des documents que la 1ʳᵉ étape avait classés sous le top-n (gain de *recall@n*, pas seulement de réordonnancement) : `size=10`→30, `20`→60, `50`/`100`→100. Le reranker note le champ court **`rerank_text`** (titre + meta_description), plus le `body` entier → ≈ 0,3 s mesuré pour 20 docs (au lieu de ≈ 6,5 s), une fenêtre de 100 courts documents restant loin sous la limite serveur Elasticsearch de 30 s. La réduction de fenêtre antérieure (50→10) avait déjà fait passer le rerank EN de ≈ 29,7 s à ≈ 6,5 s ; sur texte court, l'argument latence qui imposait de petites fenêtres a disparu.
- Mode `bm25_rerank` FR : **livré / fonctionnel** — *historique : rerank sur le nœud ML jusqu'au 2026-11-29, puis sur TEI (entrée suivante)* — endpoint `rerank-fr` (BAAI/bge-reranker-v2-m3) répond 200 en ≈ 15–17 s (à chaud), sous la limite serveur Elasticsearch de 30 s. **Cause racine identifiée** (mesurée, pas supposée) : le modèle était importé avec `max_sequence_length: 8192` et notait les `body` d'articles entiers (4,7k–26,7k caractères) → ≈ 6–12 s/doc en CPU ; ni `num_threads` ni la réduction de fenêtre seuls ne suffisaient. **Déblocage serveur appliqué** : (1) ré-import Eland avec `--max-model-input-length 512` (troncature `truncate:second` du body à ≈ 512 tokens → ≈ 1,5 s/doc) ; (2) `rerank-fr` recréé à `num_threads=4` (après arrêt du déploiement orphelin `baai__bge-reranker-v2-m3` créé par `--start`, et du défaut inutilisé `.elser-2-elasticsearch`, pour tenir le budget ML 16/16) ; (3) `RERANK_WINDOW` 50→10. **Amélioration ultérieure (2026-05-25)** : le reranker note désormais le champ court **`rerank_text`** (titre + meta_description) au lieu du `body` entier → **mesuré ≈ 0,3 s à chaud** (EN et FR), fenêtre relevée à 20 (depuis 2026-07-27 **sur-échantillonnée** `min(100, max(20, size×3))`, cf. ligne « Mode `bm25_rerank` EN » faisant autorité), plus de risque de timeout serveur et le caveat cold-start ci-dessous s'efface largement (texte court à charger/JIT ; cold-start FR mesuré ≈ 5 s, sous 30 s). **Caveat opérationnel** : `text_similarity_reranker` lit `rerank_text` dans le `_source` et **écarte des résultats les documents qui n'ont pas ce champ**. Depuis 2026-05-25 ce champ est **dérivé d'office à l'index** par le pipeline `rerank-text` (`index.default_pipeline`), donc tout **nouvel** index `*-blog-{en,fr}` est complet sans intervention. Le caveat ne vaut plus que pour un corpus **indexé avant** ce câblage : les index actuels (sans `default_pipeline`) restent incomplets tant que `make blog-setup-rerank-text` (backfill) n'a pas peuplé l'intégralité du champ. Caveat historique : la **toute première** inférence après (re)déploiement (chargement/JIT du modèle) dépassait 30 s et échouait une fois ; les requêtes suivantes passent (cf. [[rerank-fr-client-timeout]]).
- Rerankers Elasticsearch sur TEI (2026-11-29) : **livré** — `rerank-fr` **et** `rerank-en` sont des endpoints externes `hugging_face` → `tei-rerank` (`infer-host:8091`, `BAAI/bge-reranker-v2-m3`, GPU laumou), cible `make crawl-setup-rerank` (remplace `crawl-setup-rerank-fr` ; `rerank-en` sort de `crawl-setup-semantic`). Le nœud ML d'Elasticsearch, CPU seulement, mettait ≈10 s pour une fenêtre de 30 ; TEI ≈100 ms, top 10 identique. L'EN passe de `.rerank-v1` à bge-reranker-v2-m3 (même modèle que OS/Solr). Les déploiements ML `.rerank-v1` et `baai__bge-reranker-v2-m3` sont arrêtés (budget ML libéré) ; le modèle Eland reste importé. Détail : `docs/etude-comparative-ecarts-moteurs.md` §12. Les timings FR ci-dessus (15–17 s, ≈3 s) sont historiques.
- **Stack IA réduite à llama.cpp** (2026-11-30) : **livré (code + stack)** — ollama et vLLM retirés de la stack (`ollama/` renommé `llamacpp/`, profil unique `llamacpp` avec tei-embed / tei-rerank / Open WebUI) et du RAG : `rag.py` ne gère plus que les serveurs llama.cpp (`LLAMACPP_SERVERS`, ou à défaut un serveur « Défaut (env) » dérivé de `LLM_BASE_URL`) et les API distantes ; `OLLAMA_SERVERS`, `VLLM_SERVERS` et le dimensionnement `num_ctx` disparaissent. Les entrées antérieures qui citent Ollama/vLLM décrivent l'état d'alors. Détail : `llamacpp/README.md`, journal (`docs/etude-comparative-journal.md`, 2026-11-30).
- Jambe sémantique des retrievers parents (2026-11-30, lot 7 de `search_proxy`) : **livré** — `semantic_rerank`, `hybrid`, `hybrid_rerank` passent de la requête `semantic` à `knn` (`k` explicite = fenêtre de rerank ou RRF, filtres dans `knn.filter`) via `BaseSemanticSearch._semantic_leg` ; la requête `semantic` limitait le kNN au `size` de la requête (reranker et RRF privés de candidats). Sparse (ELSER) : `semantic` conservée. Aussi : clé de filtre `section` (`url_path_dir1`), paramètre `window` des retrievers de rerank, réponse vide au lieu du 400 Elasticsearch « [rank] requires [size] greater than [0] », rendu des facettes et du debug partagé avec `/compare` (`_search_shared.*.html`). Détail : `docs/etude-comparative-ecarts-moteurs.md` §20-21.
- Infra : **livré** — `docker-compose.yml` : services `search_api` (FastAPI, 8001) et `search_ui` (Flask, 5001). Côté Elasticsearch : templates et composants `crawl-*` (§5), endpoints d'inférence `elasticsearch/inference-endpoints/` (§4) et pipeline `rerank-text`, installés par `make crawl-setup-semantic`, `make crawl-setup-rerank` et `make crawl-setup-bge-m3` ; contrôle par `make crawl-status` et `make crawl-diagnosis`. Détail : `elasticsearch/README.md`. Les cibles et artefacts `blog-*` d'origine ont été remplacés le 2026-06-14 (entrée « Rationalisation »).
- Dates FR au post-process (2026-05-26) : **livré** — `shared/post_process/crawler_post_process.py` normalise désormais les dates littérales **françaises** (`"14 mars 2025"`, `"14 août 2024"`, `"1er janvier 2025"`) en `YYYY-MM-DD`. Cause racine : `%B` (strptime) est *locale-dépendant* et le conteneur `python:3.12-slim` tourne en locale C → seuls les mois **anglais** étaient reconnus, les dates FR retombaient à `null`. Fix **stdlib pur, sans locale ni modif Docker** : table `FRENCH_MONTHS` (variantes accentuées + ASCII) + helper `parse_french_date` (regex `\w` Unicode, ordinal `1er`, validation via `datetime(...)`), branché en **fallback** (Step 3) après les chemins numériques/anglais → aucune régression (vérifié : `14 mars 2025→2025-03-14`, `06 August 2024→2024-08-06`, `2023-02-01`, `01/02/2023` inchangés). Impacte la qualité de la facette **histogramme par années** sur le corpus FR.
- Indexation : **livré** — `make index INPUT=<dir> INDEX=<index>` dans un index `crawl-semantic-{en,fr}-<source>` ou `crawl-semantic-m3-{en,fr}-<source>` (§5) : embeddings calculés à l'indexation par `semantic_text`, `rerank_text` dérivé par le `default_pipeline` `rerank-text` ; contrôle des fichiers d'entrée : `themes/semantic_search/scripts/normalize_blog_input.py`.
- API : **livré** — `themes/semantic_search/rest_api/rest_api.py` + `search_router.py` (dispatch via `NlpSemanticSearchFactory`) : `POST /api/search`, `/api/facets`, `/api/rag`, `/api/mark-semantic`, `GET /api/indices`, `/api/rag/default-prompt`, `/api/rag/servers`, `/api/rag/models`, `/api/health` ; plus les routes `/api/proxy/*` de l'outil multi-moteurs (`proxy_router.py`). Détection de langue `auto` par `lang_ident_model_1` (appel legacy `_ml/trained_models/.../_infer`). Client Elasticsearch à `request_timeout=60`. Contrat : `rest_api/API_DOCUMENTATION.md`.
- UI : **livré** — `themes/semantic_search/web/search_bp.py` (Flask, proxys vers `search_api`) ; page `/elasticsearch` (`web/templates/index.html` : 5 modes côte à côte, facettes, debug, RAG par colonne). La page de comparaison multi-moteurs `/` (`compare.html`) partage avec elle les blocs `_rag_*`, `_search_shared.*` et `_query_history.*`.
- Historique des requêtes (2026-12-02) : **livré** — bouton « + » à droite du champ de requête et suggestions filtrables au focus, communs à `/elasticsearch` et à la page de comparaison `/`, fichier `data/search-history.txt`. Référence : `docs/specs-search-multi-backend.md` §4.10.
- Facettes UI (2026-05-26) : **livré** — l'ancien panneau « Optional filters » (4 inputs saisie libre) est remplacé par une navigation à **facettes multi-select** : `author` et `url_host` = cases à cocher avec compteurs (aggregations `terms`), `publication_date` = **histogramme par années** (barres cliquables, `date_histogram` `calendar_interval=year`). Le contrat `SearchFilters` change (multi-valeurs) : `author: List[str]`, `url_host: List[str]`, `years: List[int]` (remplace `publication_date_from/to`). `_build_filters` réécrit en `terms` + plage OR par années, factorisé via `_filter_clauses_by_facet` (réutilisé pour exclure une facette donnée). Nouvel endpoint **`POST /api/facets`** (`search_router.py` + `facets.py`) **query-scoped** : compteurs calculés sur le `multi_match` lexical de la requête, indépendamment du mode ; **multi-select faceté correct** (l'agg de chaque facette applique les filtres des AUTRES facettes mais pas le sien). Déclenchement **manuel** : cocher/cliquer met à jour la sélection, c'est **Search** qui relance les 4 modes ET recalcule les facettes (`runFacets` en parallèle des appels modes dans le `Promise.all`). Les valeurs sélectionnées absentes des buckets (count 0) restent épinglées/cochées. Aucune réindexation (champs déjà mappés `keyword`/`date`).
- Mode **debug** UI (2026-05-26) : **livré** — case 🔧 debug (off par défaut) qui passe `debug=true` au backend (`SearchRequest.debug`). Le router peuple `SearchResponse.debug` (`{lang, index, steps[]}`) ; chaque retriever construit `self.debug_steps` via `BaseSemanticSearch._make_step` (label, body `_search` exact, `es_took_ms`, total, top 10 hits). Décomposition **réelle** des pipelines multi-étapes, gated `debug=true` (aucun appel Elasticsearch en plus sinon) : `bm25`/`semantic` = 1 step `final` (réutilise la réponse) ; `bm25_rerank` = BM25 isolé (top `rerank_window(size)`) + rerank `final` (+1 requête) ; `hybrid` = BM25 isolé + semantic isolé + RRF `final` (+2 requêtes) ; `lang=auto` ajoute un 1er step `Language detection`. Front : `<details class="debug">` sous chaque colonne (étapes, JSON des requêtes échappé via `escapeHtml`, top hits des sous-requêtes pour comparer les classements). Vérifié API+UI au 2026-05-26 (4 modes EN, `bm25_rerank` FR → `inference_id=rerank-fr`, `auto`, `debug=false` → `debug=null`).
- Mode `hybrid_rerank` (5ᵉ mode) (2026-05-26) : **livré** — `hybrid_rerank.py` (`HybridRerankRetriever`) : `text_similarity_reranker` (champ court `rerank_text`, `inference_id=rerank-{fr,en}`, `rank_window_size=rerank_window(size)=min(100, max(20, size×3))`, fenêtre sur-échantillonnée cf. `bm25_rerank`) **enveloppant** un `rrf` (BM25 + semantic, `rank_window_size=max(50, rerank_window(size))` — le pool RRF est maintenu **≥** la fenêtre du reranker pour ne pas le priver de candidats, `rank_constant=60`) → première étape de fusion RRF reclassée par le reranker, le retrieval le plus qualitatif. Enregistré dans `NlpSemanticSearchFactory` (`registry["hybrid_rerank"]`) + `Mode = Literal[..., "hybrid_rerank"]`. UI : 5ᵉ case + 5ᵉ colonne (badge `mode-tag-hybrid_rerank`), rendu générique inchangé. Debug : 3 steps (BM25 isolé, semantic isolé, RRF+rerank `final`). Vérifié API au 2026-05-26 : `POST /api/search {mode:"hybrid_rerank"}` FR (122 hits, top reclassé) et EN (422 hits) → 200, 4 modes existants intacts.
- Recherche **RAG** `/api/rag` (2026-05-26) : **livré (code + déploiement)** ; la **vérif live de la génération est désormais débloquée** par la stack Ollama dédiée ci-dessous (un LLM OpenAI-compatible est enfin déployable, local ou distant). `rest_api/rag.py` : client **OpenAI-compatible** paresseux (`OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)`) → cible une **API externe** (OpenAI/Azure) **ou** un **Ollama** local (`/v1`) selon `LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`/`LLM_TIMEOUT` (env injectées dans `search_api`, exemples dans `.env.example`). Pipeline : `retriever.search()` (def. `hybrid_rerank`, top-5) → **un** `es.mget` sur les ids (`title,url,body`) pour récupérer le `body` (le retrieval ne rend qu'un `snippet`) → contexte numéroté `[1..k]` (body tronqué 2000 car.) → `chat.completions.create` (system : « réponds **uniquement** depuis le CONTEXTE, cite `[n]`, dans la langue de la question »). Endpoint `POST /api/rag` (`RagRequest`/`RagResponse`/`Citation`) ; LLM non configuré/injoignable → **HTTP 503 explicite** (pas de crash), via `LlmNotConfigured`. UI : la génération RAG se déclenche **par mode**, via un **bouton « 🤖 RAG » dans l'en-tête de chaque colonne** de résultats (la case globale « 🤖 RAG » et la génération auto au Search ont été **supprimées**) ; un clic envoie le `retrieval_mode` de la colonne (au lieu du `hybrid_rerank` figé) ; la réponse s'affiche dans un **panneau commun unique sous la grille**, **étiqueté du mode source** (badge `mode-tag-*`), réinitialisé à chaque nouvelle recherche, avec réponse + `[n]` transformés en **liens cliquables** vers l'URL de la citation + liste des sources ; proxy Flask `/api/rag-proxy` (passe le 503). **Correctif build** : le `Dockerfile` (stage `deps`) wire désormais `themes/semantic_search/rest_api/requirements.txt` (manifeste jusque-là jamais installé) → `openai>=1.0.0` réellement présent dans l'image partagée `elasticstack-labs:latest` (vérifié : `openai 2.38.0`). Vérifié au 2026-05-26 : rebuild OK, `/api/health` OK, `/api/rag` (sans LLM) → 503 propre côté API **et** via `/api/rag-proxy`, UI sert la 5ᵉ colonne + le toggle RAG. **Reste à vérifier** : génération réelle (réponse FR/EN sourcée) en lançant la stack Ollama (`make -C ollama up`) puis en pointant `LLM_BASE_URL`/`LLM_MODEL` dessus. **Génération paramétrable (2026-05-26)** : la génération accepte désormais une **consigne** utilisateur (bloc repliable « RAG options » : presets *Synthèse / Points clés / Réponse directe* + champ libre) injectée dans le **user prompt** (`Instruction: …`), et un **system prompt surchargeable** (champ vide = défaut dynamique par langue, sinon remplacé entièrement) ; nouveaux champs optionnels `RagRequest.instruction` / `RagRequest.system_prompt` (rétro-compatibles), `generate_answer` renvoie `(answer, prompts)`. **La consigne et le system prompt n'affectent QUE la génération, pas le retrieval** (décision produit : une consigne de forme est du bruit pour le classement BM25/embeddings) → `retriever.search(query=q…)`, le contrat de citations et le proxy Flask restent **inchangés**. Avec **🔧 debug** coché, le panneau RAG affiche en plus un `<details>` « Debug — prompts & paramètres » montrant les **prompts réellement envoyés** (system + user/contexte numéroté) et les paramètres (`retrieval_mode`, `size`, `lang`, `model`, consigne) — section `debug.rag` ajoutée côté router.
- Prompt système RAG **par défaut externalisé** (2026-05-27) : **livré** — le prompt par défaut n'est plus codé en dur dans `rest_api/rag.py` mais lu depuis un fichier éditable `rest_api/prompts/rag_system_prompt.txt` (chemin fixe relatif au module, jeton `{lang_name}` conservé), via l'accesseur `default_system_prompt()` ; fichier illisible/manquant → **fallback** sur la constante intégrée `_FALLBACK_SYSTEM_PROMPT` (warning loggé, pas de 500). `_system_prompt(lang)` supprimée : `generate_answer` sélectionne le template (édité **ou** défaut) puis substitue le jeton littéral via `.replace("{lang_name}", …)` (pas `.format`, qui casserait sur d'autres accolades) → le system prompt **réellement envoyé** est exposé dans `debug.rag.system_prompt`. **L'API est la source de vérité unique** : le prompt par défaut est **exposé par un endpoint** `GET /api/rag/default-prompt` (`search_router.py`, handler léger sans Elasticsearch/LLM renvoyant `{"system_prompt": default_system_prompt()}`, jeton `{lang_name}` brut, documenté dans `/docs` OpenAPI). Côté UI, la route Flask `index()` (`web/search_bp.py`) **récupère le prompt par fetch serveur** (httpx `GET` au rendu, timeout 5 s, fallback `""` si l'API est injoignable → warning loggé, page rendue sans 500, placeholder visible) puis l'injecte dans le template — **plus d'import du module backend** (`from …rest_api.rag import default_system_prompt` supprimé), la séparation front↔API (pur proxy HTTP, comme `api_base`) est préservée. La textarea `#rag-system` (`web/templates/index.html`) est désormais **pré-remplie** avec le texte réel (valeur Jinja autoescapée, `rows=6`, jeton `{lang_name}` visible) au lieu d'un placeholder approximatif — « ce que tu vois = ce qui est envoyé » (modulo la substitution langue). Aucun changement JS (`runColumnRag` lit déjà `#rag-system.value`), aucune nouvelle variable d'env (`SEARCH_API_URL` réutilisée). Vérifié : endpoint API (JSON, jeton brut) + chargement fichier + substitution FR/EN + fallback fichier manquant (warning, prompt intégré) + robustesse fetch (API arrêtée → textarea vide, pas de 500).
- **Sélecteur de modèle LLM dans l'UI RAG** (2026-05-27) : **livré (code, vérifié en logique)** — l'UI RAG ne cible plus un seul modèle figé par env (`LLM_BASE_URL/_API_KEY/_MODEL`) : un **dropdown « Modèle LLM »** (bloc « RAG options ») permet de choisir parmi des modèles **Ollama locaux auto-découverts** et des modèles **distants** (OpenAI/Gemini/Anthropic) servis par le **même SDK `openai`** (tous OpenAI-compatibles, on ne change que `(base_url, api_key, model)` — aucun SDK supplémentaire). Catalogue distant en **fichier committable sans secret** `rest_api/models_catalog.json` (surchargeable par `MODELS_CATALOG_PATH`) : chaque entrée `{id, label, provider, base_url, model, api_key_env}` référence le **nom** de la variable d'env, jamais la clé. Base URLs confirmées via Context7 : OpenAI `https://api.openai.com/v1`, Gemini `https://generativelanguage.googleapis.com/v1beta/openai/`, Anthropic `https://api.anthropic.com/v1/`. `rest_api/rag.py` : cache client **par `base_url`** (`_clients` + `_client_for`, remplace le mono-client) ; `discover_ollama_models()` (`GET {LLM_BASE_URL sans /v1}/api/tags` via `httpx`, échec réseau → `[]`) ; `list_models()` = Ollama découverts ∪ catalogue, chacun avec `available` (Ollama pull réussi ; distant = clé présente en env) ; `resolve_model(id)` → `(base_url, api_key, model)` **sans découverte** (`""`/None → défaut env ; `ollama:<name>` → `LLM_BASE_URL` + clé factice ; id distant → entrée catalogue + clé lue à l'appel via `os.environ`, absente → `LlmNotConfigured` → **503 propre**) ; `generate_answer(…, model_id)` renvoie désormais `(answer, model, prompts)` (modèle **résolu**). API : `RagRequest.model` (optionnel, `max_length=128`) ; `RagResponse.model` et `debug.rag.model` reflètent le modèle **résolu** (plus le global `LLM_MODEL`) ; nouvel endpoint **`GET /api/rag/models`** → `{"default": LLM_MODEL, "models": list_models()}`. UI : `web/search_bp.py` ajoute `_fetch_models()` (fetch serveur au rendu, calque `_fetch_default_system_prompt`, échec gracieux → `{"default":"","models":[]}`), `index.html` rend un `<select id="rag-model">` (1ʳᵉ option « Défaut (env) ») groupé par `provider` en `<optgroup>` ordre **Ollama / OpenAI / Gemini / Anthropic**, options `available:false` `disabled` avec « (clé manquante) » / « (non pull) » ; `runRag`/`runColumnRag` envoient `model` ; l'en-tête de réponse affiche déjà `data.model` résolu. Env/compose : `.env.example` ajoute commentés `# OPENAI_API_KEY=`/`# GEMINI_API_KEY=`/`# ANTHROPIC_API_KEY=` (requis seulement pour les modèles distants ; vides = options grisées), `docker-compose.yml` propage ces trois clés au service `search_api`. **Rétro-compat** : sans `model` (ou « Défaut (env) ») → comportement env actuel inchangé. Vérifié : syntaxe Python + JSON catalogue valides, rendu Jinja du dropdown (groupes/ordre/disabled), tests unitaires `resolve_model`/`list_models`/`discover_ollama_models` (stubs httpx/openai : défaut, `ollama:*`, distant avec/sans clé, id inconnu → 503). **Reste à vérifier en live** : `GET /api/rag/models` sur cluster + génération réelle via un modèle Ollama découvert et un modèle distant avec clé. **Hors périmètre** : pas de streaming, pas de SDK natifs, pas de refresh du dropdown sans reload, pas de réglage température/top_p par modèle, pas de persistance du choix.
- **Config RAG centralisée dans une ressource YAML** (2026-05-27) : **livré (code, vérifié en logique)** — les deux configs RAG qui vivaient **dans le code** (`rest_api/prompts/rag_system_prompt.txt` + `rest_api/models_catalog.json`) sont **fusionnées** dans un **fichier ressource unique** hors code `themes/semantic_search/resources/rag_config.yaml` (frère de `rest_api/`, committable, **aucun secret** : les modèles distants référencent toujours le **nom** de la var d'env via `api_key_env`). Chargement via **`pydantic-settings`** : nouveau module `rest_api/rag_config.py` (`RemoteModel(BaseModel)` + `RagConfig(BaseSettings)` avec `system_prompt: str` et `remote_models: List[RemoteModel]`, `model_config` `yaml_file=…/resources/rag_config.yaml`, `env_prefix="RAG_"`, `extra="ignore"`, `settings_customise_sources` ordonné `init → env → YAML → secrets` donc **override possible par `RAG_*`**, sinon le YAML fait foi). `_CONFIG_PATH` = chemin **absolu** (`Path(__file__).resolve().parent.parent / resources / rag_config.yaml`, robuste quel que soit le CWD) **surchargeable par `RAG_CONFIG_PATH`**. `@lru_cache get_rag_config()` instancie **une fois** ; **dégradation gracieuse** (try/except : fichier manquant, YAML invalide, erreur de validation Pydantic, PyYAML absent → warning loggé + `RagConfig` vide → fallbacks de `rag.py`, **jamais de 500**). `rest_api/rag.py` **délègue** ses deux accesseurs : `default_system_prompt()` = `get_rag_config().system_prompt.strip() or _FALLBACK_SYSTEM_PROMPT` (constante intégrée conservée) ; `load_remote_catalog()` = `[m.model_dump() for m in get_rag_config().remote_models]` (rend des **dicts** → `list_models`/`resolve_model`/`generate_answer` **inchangés**). Orphelins retirés (dûs à ce changement) : `import json`, `_CATALOG_PATH`/`MODELS_CATALOG_PATH`, cache `_remote_catalog`, `_PROMPT_PATH` et la lecture `.txt`/JSON ; anciens fichiers supprimés (le dossier `prompts/` devenu vide est conservé). `requirements.txt` : ajout `pydantic>=2`, `pydantic-settings>=2.2`, `PyYAML>=6.0`. `.env.example` : note commentée `# RAG_CONFIG_PATH=` (remplace conceptuellement `MODELS_CATALOG_PATH`, qui n'était pas documenté). **Validation Pydantic** : un `api_key_env` mal orthographié — jusqu'ici silencieusement ignoré — devient une **erreur visible** (warning + dégradation). **Aucune modif** `docker-compose.yml` (le YAML est embarqué dans `themes/`, déjà copié en prod / monté en dev). **Hors périmètre** : pas de déplacement des scalaires `LLM_*` dans `RagConfig`, pas de hot-reload, pas d'interpolation `${VAR}`. Signature `pydantic-settings` (`settings_customise_sources` + `YamlConfigSettingsSource`) confirmée via Context7. **Reste à vérifier en live** : rebuild image (deps présentes) + `GET /api/rag/default-prompt` (prompt migré identique) + `GET /api/rag/models` (3 distants + Ollama) + dégradation sur YAML invalide / `RAG_CONFIG_PATH` inexistant.
- **Correctif 503 « temperature is deprecated » + profils de modèle tous backends** (2026-07-27) : **livré (code + vérifié bout-en-bout)** — une génération RAG avec **Claude Opus 4.8** échouait en **503** : `rag.py` envoyait inconditionnellement `temperature=0` à `chat.completions.create`, or Anthropic a **retiré** `temperature`/`top_p`/`top_k` sur ses modèles récents (Opus 4.7/4.8, Sonnet 5, Fable 5) — leur endpoint OpenAI-compatible renvoie HTTP 400 si le paramètre est présent, emballé en `LlmNotConfigured` → 503. **Approche (option A)** : la table glob `local_models` du YAML (indexant déjà un comportement par nom de modèle résolu via `_merge_system_into_user`/`_rearticulate_guard`) est **généralisée en profils de modèle couvrant TOUS les backends** (local + distant) — son glob matchait déjà les noms distants, seuls son nom/sa doc la restreignaient à tort au « local ». `rag_config.py` : classe `LocalModel`→**`ModelProfile`** (docstring réécrite « tous backends ») + nouveau champ **`send_sampling_params: bool = True`** ; attribut `RagConfig.local_models`→**`model_profiles`** (var d'env `RAG_LOCAL_MODELS`→`RAG_MODEL_PROFILES`) ; fallback `model_construct` mis à jour. `rag.py` : les deux accesseurs itèrent `.model_profiles` ; nouveau **`_send_sampling_params(model)`** (même patron glob 1er-gagnant, défaut `True`) ; `generate_answer` construit `kwargs` **conditionnellement** (`temperature=0` seulement si `_send_sampling_params(model)`), branche Ollama `num_ctx` inchangée. YAML `rag_config.yaml` : section `local_models:`→`model_profiles:` (commentaire « s'applique à TOUS les backends » + doc `send_sampling_params`), entrées `*gemma*`/`*mistral*` inchangées (défaut `true`) + 4 nouvelles entrées `*claude-opus-4-7*`/`*claude-opus-4-8*`/`*claude-sonnet-5*`/`*fable*` à `send_sampling_params: false`. **Un seul endroit fait autorité** pour les particularités par modèle (prompt + paramètres de requête). Vérifié : import `rag_config`+`rag` (YAML renommé chargé, 6 profils peuplés), `_send_sampling_params("claude-opus-4-8")→False`, `("claude-sonnet-4-6")→True`, `("gemma2")→True`, `("claude-fable-5")→False` ; **bout-en-bout sur le cluster** — `POST /api/rag` avec `anthropic:claude-4-8-opus` → réponse FR sourcée `[n]`, **plus de 503** ; **régression** : génération avec le modèle local par défaut (gemma via llama.cpp, qui envoie toujours `temperature=0`) → réponse OK. **Compromis assumé** : pour les modèles qui refusent `temperature`, le `temperature=0` est perdu (déterminisme d'échantillonnage non forçable via l'API — retrait Anthropic, inhérent) ; qualité/ancrage du RAG inchangés. Lève l'item « pas de réglage température/top_p par modèle » du hors-périmètre du sélecteur de modèle (2026-05-27), désormais partiellement traité (gate on/off par modèle, pas un réglage de valeur).
- **Rationalisation des artefacts Elasticsearch `blog` → `crawler` générique** (2026-06-14) : **livré** — les deux familles parallèles d'artefacts Elasticsearch (`blog-*` du prototype + `crawler*` générique) qui indexaient la même sortie de crawl sont **fusionnées** en **un modèle de données unique** décliné en variantes **`en`/`fr`**, organisé **source (crawl) → feature (minimal | +ner | +semantic) → index cible**. Nouvelle convention d'index, **6 patterns mutuellement exclusifs** à **préfixe littéral `crawl-`** : `crawl-{en,fr}-*` (minimal), `crawl-ner-{en,fr}-*` (+ner, `default_pipeline=crawler-ner`), `crawl-semantic-{en,fr}-*` (+semantic, `default_pipeline=rerank-text`). Le préfixe `crawl-` (au lieu d'un wildcard en tête `*-crawl-…`) **évite la collision** avec les index templates built-in de même priorité (`logs-*`/`metrics-*`/`synthetics-*`/…) : aucun built-in ne commençant par `crawl`, ces patterns ne chevauchent aucun built-in à n'importe quelle priorité — sans quoi `make crawl-setup-minimal` échouait sur un `illegal_argument_exception` (templates de même priorité 100 aux patterns chevauchants). Composants : `crawler-settings` (shards/replicas, **plus** de `default_pipeline`), `crawler-mappings-{en,fr}` (modèle de base crawler complet + analyseur `english`/`french` sur `title`/`meta_description`/`headings`/`body`), `crawler-mappings-ner` (inchangé), `crawler-mappings-semantic-{en,fr}` (redéfinit `body`+`copy_to`, ajoute `body_semantic`→`elser-en`/`e5-multi` + `rerank_text`). Le `default_pipeline` vit désormais sur les index templates ner/semantic (`template.settings`), plus sur `crawler-settings`. **`blog-router.json` supprimé** (chaque source est mono-langue, indexée directement). Scripts : `scripts/lib.sh` (helpers partagés `put`/`ensure_inference`/`install_base_components`) sourcé par `setup-{minimal,ner,semantic}-stack.sh` (idempotents, chacun ré-installe les composants de base). Makefile : groupe `# === Crawler indexing ===` — `crawl-setup-{minimal,ner,semantic}`, `crawl-setup-rerank-fr`, `crawl-status`, `crawl-backfill-rerank-text`, `crawl-reset`, `crawl-reset-inference` (remplacent `blog-*` + `crawler-setup`/`crawler-status`). **Les modes de recherche pointent désormais sur `crawl-semantic-{en,fr}-*`** : `.env.example` met `BLOG_INDEX_EN=crawl-semantic-en-elastic-search-labs` / `BLOG_INDEX_FR=crawl-semantic-fr-…` (override env, **aucune modif de `base_semantic_search.py`** ; le renommage `BLOG_INDEX_*`→`CRAWL_INDEX_*` reste en follow-up). **Suppressions** : `blog-settings.json`, `blog-mappings-{common,en,fr}.json`, `crawler-mappings-{base,semantic}.json`, `pipelines/blog-router.json`, `index-templates/blog-{en,fr}-template.json` + `es-crawler-template-{minimal,ner,semantic}.json`, `scripts/setup-{blog,crawler}-stack.sh`. Docs alignées (`elasticsearch/README.md` réécrit en une doc « Crawler indexing », `REFERENCE_GUIDE.md` §1.5/§2.5, `README.md` racine). Vérifié : 14 JSON valides, `make help`/`make -n crawl-status` OK, plus aucune cible `blog-*`/`crawler-setup`. **Reste à vérifier en live** : install end-to-end des 3 stacks + simulation des 6 patterns + indexation/recherche sur le cluster.
- **3ᵉ moteur LLM `llama.cpp`** (2026-06-24) : **livré (code + stack, vérifié en logique)** — ajout d'une **3ᵉ alternative de moteur d'inférence local**, `llama.cpp` (`llama-server`), **strictement symétrique** au chemin vLLM (serveur OpenAI-compatible, un seul modèle servi, **pas de clé**). **Double miroir** : (1) **stack `ollama/`** — nouveau profil `llamacpp` (`make llamacpp-up`) : service `llamacpp` (`ghcr.io/ggml-org/llama.cpp:server-cuda`, port `:8080/v1`, GGUF auto-téléchargé depuis HF via `-hf` dans le volume cache `${PROJECT_NAME}-llamacpp-models`, `--alias` = id exposé, GPU `deploy`, healthcheck `/health`) lancé par le wrapper `scripts/start-llamacpp.sh` (miroir allégé de `start-vllm.sh`, **sans** le correctif Error 803 spécifique vLLM) + compagnon `open-webui-llamacpp` ; cibles Makefile `llamacpp-up`/`-exec`/`restart-`/`logs-`/`logs-webui-` (+ `down`/`reset`/`.PHONY`/help) ; bloc `.env`/`.env.example` `LLAMACPP_*`. (2) **App RAG** (`rest_api/rag.py`) — `llamacpp` devient le **4ᵉ type de serveur découvrable** : `LLAMACPP_SERVERS`, `llamacpp_servers()`, `discover_llamacpp_models()`, branche `kind="llamacpp"` dans `list_servers()`, map dans `models_for_server()`, branche `llamacpp:` dans `resolve_model()` → `(_v1(root), "not-needed", name)`. **DRY** : la découverte vLLM/llama.cpp étant byte-identique (`GET <root>/v1/models`, forme OpenAI), factorisée dans `discover_openai_models(root, provider)` (vLLM/llama.cpp = wrappers) + `_parse_servers(env_str)` partagé. Front `index.html` : `llamacpp` (label « llama.cpp (local) ») ajouté aux **3 listes codées en dur** (serveur Jinja, modèle Jinja, `PROVIDER_LABELS`+boucle JS). Câblage racine : `docker-compose.yml` (`LLAMACPP_SERVERS` sur `search_api`), `.env.example` + `README.md` (note « RAG avec llama.cpp »). **`_is_ollama_target`/`num_ctx` inchangés** (llama.cpp, comme vLLM, ne reçoit pas `num_ctx`). Vérifié : `ast.parse` rag.py, `compose config -q --profile llamacpp`, `make help` liste `llamacpp-up`, test unitaire stubs httpx (`discover_llamacpp_models` → `[{"id":"llamacpp:qwen2.5-1.5b",…}]`, `list_servers` contient `kind=llamacpp`, `resolve_model("llamacpp:…","llamacpp")` → `("…:8080/v1","not-needed","qwen2.5-1.5b")`, wrapper vLLM intact, config manquante → `LlmNotConfigured`). **Reste à vérifier (hôte GPU)** : `make -C ollama llamacpp-up` + `curl /v1/models`+`/health`, `/api/rag/servers` contient `kind:"llamacpp"`, génération RAG bout-en-bout via l'UI.
- **Indexation `semantic_text` BGE-M3 en parallèle d'e5** (2026-06-25) : **livré (code, vérifié en logique)** — on peut désormais créer/indexer des index dont `body_semantic` est porté par le modèle dense multilingue **BGE-M3** (`BAAI/bge-m3`, 1024-dim) **sans casser l'existant** (e5-multi FR / ELSER EN intacts). Approche **additive, sélection par pattern d'index** : un nouvel index `crawl-semantic-m3-{en,fr}-*` câble automatiquement `body_semantic`→`bge-m3` via les templates dédiés `crawl-{en,fr}-semantic-m3-template` (`composed_of` `crawler-settings` + `crawler-mappings-{en,fr}` + `crawler-mappings-semantic-m3-{en,fr}`, `default_pipeline=rerank-text`, priorité 200) ; les patterns existants `crawl-semantic-{en,fr}-*` continuent d'utiliser e5/ELSER. Patterns **disjoints** (segment `m3-` intercalé → pas de collision). **Un seul endpoint `bge-m3`** (multilingue) sert EN+FR ; analyseurs `english`/`french` et rerankers `rerank-{en,fr}` restent par langue. **Aucun changement Python** : le champ reste `body_semantic`, donc `SemanticRetriever` et les rerankers fonctionnent tels quels dès qu'on pointe `BLOG_INDEX_*` sur un index m3 (pas de nouveau retriever/mode/`factory.py`). BGE-M3 n'étant pas natif Elasticsearch, il est **importé via Eland** (`task-type text_embedding`, `--max-model-input-length 512`) par la cible dédiée **`make crawl-setup-bge-m3`** (garde d'idempotence sur `GET /_ml/trained_models/baai__bge-m3`, puis create/update `PUT /_inference/text_embedding/bge-m3`), calquée sur `crawl-setup-rerank-fr` ; `make crawl-setup-bge-m3` installe les 2 composants + 2 templates m3 (après l'endpoint, cf. correctif d'ordre du 2026-07-21). **Budget ML** : `bge-m3` à `num_threads=2` et `e5-multi` descendu 4→2 → bilan 13 proc. sur 16 (cf. [[ml-processor-budget]]) ; `num_threads` non modifiable in-place → sur cluster existant, `make crawl-reset-inference` (qui supprime aussi `bge-m3`) puis re-setup (cf. [[es-inference-update-num-threads]]). `crawl-status` simule désormais 8 patterns. Fichiers : `elasticsearch/inference-endpoints/bge-m3.json`, `components/crawler-mappings-semantic-m3-{en,fr}.json`, `index-templates/crawl-{en,fr}-semantic-m3-template.json` ; modifiés : `e5-multi.json` (4→2), `scripts/setup-semantic-stack.sh`, `Makefile` (`crawl-setup-bge-m3`/`crawl-reset-inference`/`crawl-status`), `elasticsearch/README.md`. Vérifié : 5 JSON valides, `make -n crawl-{status,setup-bge-m3,reset-inference}` OK. **Reste à vérifier en live (hôte GPU/ML)** : import Eland + déploiement `bge-m3` (`routing_state: started`), simulation des patterns m3 (`inference_id=bge-m3`) vs `crawl-semantic-fr-x` (toujours `e5-multi`), indexation réelle (embeddings dans `body_semantic.inference`), recherche `semantic` sur un index m3, budget ML ≤ 16 (aucun 429). **Hors périmètre** : pas d'éval comparative e5 vs BGE-M3 (nDCG).
- Stack **Ollama dédiée** (2026-05-26) : **livré**, **remplacé le 2026-11-30** par la stack `llamacpp/` (ollama retiré) — sous-dossier autonome/portable `ollama/` (`docker-compose.yml` + `.env.example` + `README.md`) lançant un serveur **Ollama** (API OpenAI-compatible `/v1`, port `11434`) pensé pour **simuler un LLM distant** : lançable **en local** (GPU basique) ou **copié sur une machine à GPU puissantes**. Découplé de la stack principale (pas de réseau partagé `labs-net`) ; accès par **port publié** uniquement. Service serveur `ollama` (GPU inline `deploy.resources.reservations.devices` `driver: nvidia`/`count: all`, `OLLAMA_HOST=0.0.0.0`, volume nommé `${PROJECT_NAME}-ollama-models`, healthcheck `ollama list`) + init one-shot `ollama-pull` (auto-pull au `up`, idempotent) ; modèle par défaut `llama3.2:3b` (~2 Go, tient sur 8 Go VRAM, p.ex. RTX 2070 Super ; un 8B `llama3.1`/`qwen2.5:7b` aussi). Service `open-webui` (interface web de chat, image `ghcr.io/open-webui/open-webui:main`, port `3000:8080`, `OLLAMA_BASE_URL=http://ollama:11434`, volume `${PROJECT_NAME}-open-webui-data`, `depends_on` ollama healthy) — front-end **humain** par-dessus le même serveur Ollama, en complément du câblage **machine** `search_api`. Câblage `search_api` : `extra_hosts: host.docker.internal:host-gateway` (ajouté au `docker-compose.yml` principal, indispensable sur Linux pour le cas **même machine**) ; `LLM_BASE_URL=http://host.docker.internal:11434/v1` (même machine) ou `http://<gpu-host-ip>:11434/v1` (distante), `LLM_API_KEY=ollama` (factice), **`LLM_MODEL` ∈ `OLLAMA_MODELS`**. `ollama/Makefile` **autonome** (cibles `up`/`down`/`pull`/`logs`), copiable seul sur une machine GPU distante ; quick start README + détail dans `ollama/README.md` (prérequis NVIDIA Container Toolkit, fallback CPU = commenter le bloc `deploy:`). **Aucune modif du code applicatif** (`rag.py`, retrievers, UI). Reste hors périmètre : pas d'intégration dans `docker-compose.yml` principal, pas de TLS/auth devant Ollama.
- **Sélection explicite de l'index dans l'UI** (2026-07-02) : **livré** — l'UI ne choisit plus l'index **implicitement** via la langue. `CRAWL_INDEX_{EN,FR}` (renommées depuis `BLOG_INDEX_*`, cf. entrée dédiée) deviennent des **tableaux JSON** de noms/patterns glob (ex. `["crawl-semantic-fr-*","crawl-semantic-m3-fr-*"]`) ; parseur `BaseSemanticSearch._index_patterns_for(lang)` (JSON array → liste nettoyée, chaîne nue tolérée en rétro-compat, défauts `crawl-semantic-{en,fr}-*`). `_index_for(lang, index=None)` : `index` fourni → retourné tel quel ; sinon patterns joints en cible multi-index (défaut fonctionnel API directe). Nouvel endpoint **`GET /api/indices?lang=en|fr`** (`_es_client.cat.indices`, noms seuls triés `index:asc`, 0 match toléré) → liste des index **réellement existants** matchant les patterns. Validation `_resolve_index(lang, index)` : `index` doit matcher un pattern (`fnmatch`) sinon **400** (empêche d'interroger un index arbitraire) ; câblée sur `/api/search`, `/api/rag`, `/api/facets` (+ champ `index` propagé à `retriever.search(index=…)`, au bloc debug et au `fetch_passages` RAG). Les 5 retrievers acceptent `index: Optional[str]` et appellent `_index_for(lang, index)`. **Facettes plein-index figées** : `build_facets_body` bascule sur `match_all` quand `query` est absente (`FacetsRequest.query` devient optionnelle) → les 3 aggs (author/url_host/years) couvrent **tout l'index**, calculées **une fois** à la sélection de l'index puis non recalculées par recherche (plus de multi-select croisé). Schémas : `+ index` sur `SearchRequest`/`RagRequest`/`FacetsRequest`. Proxy Flask `/api/indices-proxy`. Front (`index.html`) : `auto` retiré du sélecteur de langue (défaut `fr` depuis le 2026-11-27, `en` auparavant ; `_detect_lang` conservé pour l'API directe mais plus sollicité par l'UI), nouveau `<select id="index">` peuplé dynamiquement (`populateIndices(lang)` → présélectionne le 1ᵉʳ index contenant `elastic-blog` s'il existe, sinon le 1ᵉʳ de la liste — ajusté le 2026-11-27 car `crawl-semantic-fr-franceinfo-fr` passait devant par ordre alphabétique ; bouton Search désactivé si 0 index), `loadFacets()` (POST `/api/facets-proxy {lang,index}` sans query + **reset** de la sélection de filtres), `size` en **liste fermée** 10/20/30/40/50/100 (défaut 10). Écouteurs : langue → `populateIndices`, index → reset+`loadFacets`, chargement page → `populateIndices`. Le `Promise.all` du submit ne recalcule plus les facettes (`runFacets` retiré) ; `runMode`/`runRag` envoient `index`. **Décisions** (validées) : pas d'entrée « Tous » (un seul index concret, cf. `OUT_OF_SCOPE.md`), facettes non filtrées par la requête. Docs : `.env.example` (format tableau + commentaire), `rest_api/API_DOCUMENTATION.md` (champ `index`, `GET /api/indices`, note sélection explicite). Vérifié : compilation Python des 10 fichiers + logique de parsing/`fnmatch` (array JSON, chaîne nue, défauts, match/no-match). **Reste à vérifier en live** : `GET /api/indices?lang=fr` vs `_cat/indices`, facettes plein-index, 400 sur index non conforme, UI bout-en-bout (langue→liste→facettes immédiates→recherche filtrée facettes inchangées→RAG par colonne).
- **Cible de diagnostic `make crawl-diagnosis`** (2026-07-02) : **livré** — nouveau script hôte `elasticsearch/scripts/diagnose-inference.py` (stdlib pure : `urllib`+`json`, pas de dépendance) + cible Makefile `crawl-diagnosis`. Objectif : détecter en amont les endpoints d'inférence manquants (cause typique d'un `500`/`404 text_similarity_reranker` après un `crawl-reset-inference` — cf. `[[rerank-fr-client-timeout]]`). Le script (1) lit `CRAWL_INDEX_{EN,FR}` (env réel sinon `.env`, parsing tableau JSON **identique** à `BaseSemanticSearch._index_patterns_for`), (2) résout chaque liste de patterns vers les index **existants** (`_cat/indices?expand_wildcards=open`), (3) lit le mapping de chaque index et collecte les `inference_id`/`search_inference_id` des champs `semantic_text` (endpoints **déclarés dans les templates** : `elser-en`/`e5-multi`/`bge-m3`), (4) ajoute le **reranker de chaque langue** (`rerank-en` EN, `rerank-fr` FR) requis par les modes `bm25_rerank`/`hybrid_rerank` (non déclarés dans les mappings), puis (5) vérifie l'existence de chaque endpoint (`GET /_inference/<id>` → 200). Sortie colorée par endpoint (✓/✗ + `task_type`/`service` + raison), **exit 1** si un manque (utilisable en garde CI), **exit 2** si cluster injoignable. Vérifié sur le cluster : résolution FR (`crawl-semantic-fr-*`→`e5-multi`, `crawl-semantic-m3-fr-*`→`bge-m3`) + `rerank-en`/`rerank-fr`, tous ✓ ; chemin négatif (endpoint bidon → 404 → ✗). Documenté dans `elasticsearch/README.md` (§Verify). **Périmètre** : vérifie l'**existence** de l'endpoint (le mode d'échec observé était un 404), pas l'état de déploiement du modèle sous-jacent.
- **Renommage env `BLOG_INDEX_*` → `CRAWL_INDEX_*`** (2026-07-02) : **livré** — follow-up de la rationalisation `blog`→`crawler` (2026-06-14) enfin traité : les variables d'env qui ciblent les index de recherche portent désormais un nom cohérent avec la convention `crawl-*`. Renommage **franc** (pas d'alias rétro-compat ; `.env` mis à jour dans le même lot). Lecteur unique côté code : `BaseSemanticSearch._index_patterns_for` lit `CRAWL_INDEX_{EN,FR}` (défaut aligné `crawl-semantic-{en,fr}-*` au lieu de l'ancien `blog-{en,fr}` obsolète). Aucune modif `docker-compose.yml` (le var est chargé via `env_file: .env`, jamais listé explicitement). Fichiers : `base_semantic_search.py`, `.env`, `.env.example`, `elasticsearch/scripts/diagnose-inference.py` (lecteur du diagnostic) + références doc (`rest_api/API_DOCUMENTATION.md`, `search_router.py` docstrings, `elasticsearch/README.md`, `Makefile` help `crawl-diagnosis`). `OUT_OF_SCOPE.md` : item retiré. Vérifié : compilation Python + `make crawl-diagnosis` bout-en-bout (résout `CRAWL_INDEX_FR` → index existants → endpoints ✓).
- **Condensation à l'affichage des passages sémantiques** (2026-07-02) : **livré** — raffinement de la mise en évidence sémantique ci-dessous, **front pur** (`web/templates/index.html`, aucun appel ML/API, budget 16/16 préservé). Le semantic highlighter d'Elasticsearch renvoie des **chunks entiers** (~950–1500 car., taille fixée à l'indexation par le chunking `semantic_text` `sentence/max_chunk_size:250` ; `fragment_size` **ignoré** par ce highlighter, seul `number_of_fragments` agit) → peu lisible. Nouveau helper JS `condenseSemantic(text, query)` : termes de requête déaccentués (`deburr`, len ≥ 3, hors stopwords FR+EN), découpe en phrases (`.!?`), score chaque phrase = nb de termes distincts présents, retient la meilleure (+ voisine si trop courte, plafond ~300 car.) et entoure les termes de `<mark>` ; `bestSemanticExtract` choisit le chunk au meilleur recouvrement (égalité → 1ᵉʳ, i.e. meilleur score Elasticsearch). **Repli gracieux** si aucun mot commun (match purement sémantique/paraphrase) : tête du chunk (~200 car. + « … »), sans marque. `renderHits` : « Correspondance sémantique » = extrait condensé + `<details>` « Passage complet » avec le(s) chunk(s) entier(s) échappé(s) (contexte préservé). Requête lue depuis `lastSearch.query`. **Limite assumée** : sélection de phrase **lexicale** (le chunk, lui, est déjà choisi sémantiquement) ; un affinage cross-encoder (`rerank_scores`, ~1 appel `_inference/rerank`/hit) est **volontairement écarté** ici (pas de charge ML additionnelle). Backend/API/retrievers **inchangés**.
- **Mise en évidence des rapprochements sémantiques + score reranker par hit** (2026-07-02) : **livré** — l'UI de comparaison expose désormais *pourquoi* un document remonte en sémantique. (A) **Semantic highlighter natif** : nouvelle config `HIGHLIGHT_CFG_SEMANTIC` (= highlight lexical `body` + `body_semantic` `{type:"semantic", number_of_fragments:3, order:"score"}`) branchée sur `semantic`/`hybrid`/`hybrid_rerank` (les modes lexicaux `bm25`/`bm25_rerank` gardent le seul snippet `body`). `_format_hits` capte les fragments → champ réponse `semantic_snippets: List[str]` (chunks du champ dense responsables du match, classés par score, sans `<mark>`). Vérifié OK **dans** un retriever RRF et un `text_similarity_reranker`, dense e5 **et** externe bge-m3. (B) **Score reranker par hit** : nouveau helper `BaseSemanticSearch.rerank_scores(inference_id, query, texts)` (`POST _inference/rerank/<id>` `{query,input[]}` → remappe `relevance_score` par `index`, tolérant : toute erreur — endpoint absent, cf. [[rerank-fr-client-timeout]] — → `None`, jamais de 500). Router `/api/search` : pour `*_rerank` le `_score` Elasticsearch **est** déjà le score cross-encoder (`rerank_score = score`, aucun appel en plus) ; pour les autres modes, **un** appel de scoring sur le `rerank_text` des hits (déjà dans `_source`, capté en interne via `_rerank_text` puis droppé à la sérialisation). Champ réponse `rerank_score: Optional[float]` (logit non borné, peut être négatif). UI (`index.html`) : bloc « Correspondances sémantiques » sous chaque hit sémantique + `rerank=` dans la ligne meta. Schémas `SearchHit` étendus. **Décision** : score reranker calculé à chaque recherche pour les 3 modes non-rerank (≈ appel court, budget ML OK), repli gracieux si indisponible. **Périmètre** : UI de comparaison (`/api/search` + retrievers + front) ; RAG et API directe inchangés. Vérifié en live sur `crawl-semantic-fr-franceinfo-fr` (5 modes) : `semantic`/`hybrid`/`hybrid_rerank` → `semantic_snippets` peuplés ; `bm25`/`bm25_rerank` → vides ; `rerank_score` renseigné partout, `== score` pour les modes rerank ; pas de fuite `_rerank_text` dans la réponse ; endpoint reranker bidon → `null` sans 500.
- **Correctif d'ordre : templates m3 déplacés vers `crawl-setup-bge-m3`** (2026-07-21) : **livré** — bug d'ordre de dépendance intrinsèque. `setup-semantic-stack.sh` (via `crawl-setup-semantic`) créait les composants/templates `crawler-mappings-semantic-m3-{en,fr}` + `crawl-{en,fr}-semantic-m3-template` dont `body_semantic`→`bge-m3` porte des `index_options.dense_vector.type:bbq_hnsw` **explicites** ; Elasticsearch valide ces `index_options` **à la création du template**, ce qui exige que le `model_settings` de l'endpoint `bge-m3` existe déjà. Or `bge-m3` est construit **après** `semantic` (restore comme Quick Start) → `400 mapper_parsing_exception: Model settings must be set … for inference ID [bge-m3]` (échec à l'étape `[4/8]` de `stack-restore-elastic`, et sur tout `make crawl-setup-semantic` d'un cluster neuf). Les composants non-m3 passent car sans `index_options` explicites (Elasticsearch diffère la résolution de l'`inference_id` à l'ingest). **Fix** : les 4 templates m3 sont retirés de `setup-semantic-stack.sh` et créés par `crawl-setup-bge-m3` en `[4/4]`, **après** le PUT de l'endpoint (les `index_options` valident). Chaque cible devient auto-cohérente : `crawl-setup-semantic` n'a plus de dépendance externe (Quick Start neuf OK), `crawl-setup-bge-m3` crée endpoint **puis** templates m3. `stack-restore-elastic.sh` **inchangé** (son ordre `semantic → rerank-fr → bge-m3` construit déjà les templates m3 après l'endpoint). Docs alignées (`elasticsearch/README.md`, `docs/memo-elasticsearch-licence-reset.md`). Vérifié : `make -n crawl-setup-bge-m3` rend les 4 PUT en `[4/4]`, plus aucun `semantic-m3` dans `setup-semantic-stack.sh`. **Reste à vérifier en live** : séquence `stack-backup → reset → restore` passe `[4/8]`, `crawl-diagnosis` vert.
- **Correctif : serveur LLM llama.cpp masqué (liste modèles vide + 503 « Connection error »)** (2026-07-22) : **livré** — dans l'UI RAG, choisir « llama.cpp (local) » affichait une liste de modèles **vide** (seul « Défaut (env) ») et la génération renvoyait `[503] LLM request failed: Connection error`. **Cause racine unique** (reproduite en live) : **collision d'identifiant de serveur**. Les 3 backends locaux partageaient le **même id `infer`** dans `.env` (`OLLAMA_SERVERS="infer=…:11434"`, `VLLM_SERVERS="infer=…:8000"`, `LLAMACPP_SERVERS="infer=…:8080"`) ; `models_for_server()` testait le dict Ollama **en premier** par id seul → `server=infer` matchait Ollama → découverte sur `:11434` (Ollama arrêté) → `[]`, la branche llama.cpp jamais atteinte. Le 503 suivait : aucun modèle `llamacpp:*` sélectionnable → génération avec `model=""` (Défaut env) → `resolve_model("")` pointait `LLM_BASE_URL=…:11434/v1` (Ollama arrêté) → `APIConnectionError` → 503. **Fix = config + durcissement code**. *Config* : ids **distincts** dans `.env`/`.env.example` (`ollama=`/`vllm=`/`llamacpp=`, le libellé à gauche du `=` est indépendant du host) **et** défaut env repointé sur le serveur llama.cpp qui tourne (`LLM_BASE_URL=http://infer-host:8080/v1`, `LLM_MODEL=gemma-3-4b-it-Q4_K_M`, `LLM_API_KEY=not-needed`) ; conteneur `search_api` recréé (env figé à la création). *Code (identité = `(kind, id)`)* : `models_for_server(server_id, kind=None)` dispatche **par kind** quand fourni (table `{ollama,vllm,llamacpp}` + `remote` → catalogue par provider), sinon repli sur le comportement id-only (rétro-compat API directe) → la branche llama.cpp devient atteignable même si un autre kind partage l'id ; `GET /api/rag/models` accepte `kind: Optional[str]` ; `web/search_bp.py` (`_fetch_models(server, kind)`, `index()` déduit le kind du serveur par défaut, `rag_models_proxy` forwarde `kind`) ; `index.html` (option `data-kind`, listener `change` + `populateModels(serverId, kind)` lisant `selectedOptions[0].dataset.kind`, robuste aux ids dupliqués). **`resolve_model`/`RagRequest`/`list_servers` inchangés** (la génération dispatche déjà par préfixe du model_id `ollama:`/`vllm:`/`llamacpp:` → pas de collision dès qu'un modèle `llamacpp:*` est sélectionnable). Fichiers : `rest_api/rag.py`, `rest_api/search_router.py`, `web/search_bp.py`, `web/templates/index.html`, `.env`, `.env.example`. **Vérifié** : `GET /api/rag/models?server=llamacpp&kind=llamacpp` → `models` contient `llamacpp:gemma-3-4b-it-Q4_K_M` (plus `[]`) ; rétro-compat sans `kind` (repli) OK ; UI bout-en-bout → modèle gemma listé → génération 200 sourcée (plus de 503) ; modes remotes et API directe `/api/rag` inchangés.

- Mode `semantic_rerank` et page `/compare` (2026-11-29, `feat_multi_engine`) : **livré** — retriever `semantic_rerank.py` (`text_similarity_reranker` autour de la requête `semantic`, même `rerank_text` / `rerank_window(size)`) enregistré dans la factory, utilisé par l'adaptateur Elasticsearch de `search_proxy` ; le `Mode` de `/api/search` ne l'expose pas (page `/` inchangée : 5 modes). Options et rendu RAG de `index.html` extraits dans des partials partagés avec la page multi-moteurs `/compare` (`_rag_options.html`, `_rag_shared.css.html`, `_rag_shared.js.html`), rendu de la page `/` identique ; lien vers `/compare` dans l'en-tête. Détails : `docs/specs-search-multi-backend.md` §4.3.

### Reste à faire
- Migrer `_detect_lang` vers l'Inference API moderne (`POST /_inference/text_classification/lang-ident`) au lieu de l'appel legacy `_ml/trained_models/lang_ident_model_1/_infer`. `elasticsearch/inference-endpoints/lang-ident.json` existe mais n'est installé par aucun script : le brancher dans `setup-semantic-stack.sh`. Différé (cf. [[followups-out-of-scope]] §3).
- Évaluation quantitative (nDCG, rappel) : traitée par l'outil multi-moteurs, lot 5 ([`specs-search-multi-backend.md`](specs-search-multi-backend.md) §4.6).

### Prochaine étape
- Aucune sur le prototype seul : les travaux en cours portent sur l'outil multi-moteurs (lots 5 et 8, [`specs-search-multi-backend.md`](specs-search-multi-backend.md) §4.6 et §4.7).

## 2. Données

### Source

Sortie JSON du crawler (`crawler/`), post-traitée par `make crawl-post-process`
(`shared/post_process/crawler_post_process.py`, qui normalise notamment les
dates, françaises comprises). Corpus indexés au 2026-12-02 : blog Elastic FR,
franceinfo FR, RFI EN (index au §5). Exemple de document :

```json
{
  "id": "9a81a1b071b31132ef425b81ac77682854397aa5",
  "last_crawled_at": "2025-06-16T08:39:06Z",
  "title": "Scalar quantization optimized for vector databases",
  "body": "Elasticsearch is packed with...",
  "meta_description": "Optimizing scalar quantization...",
  "headings": ["Scalar quantization optimized...", "Introduction", "..."],
  "url": "https://www.elastic.co/search-labs/blog/...",
  "url_host": "www.elastic.co",
  "url_path": "/search-labs/blog/...",
  "publication_date": "2024-04-25",
  "author": ["Thomas Veasey", "Benjamin Trent"],
  "links": ["...", "..."]
}
```

### Champs utilisés

- **Recherche plein texte** : `title`, `meta_description`, `headings`, `body`
- **Recherche sémantique** : `body`, copié dans `body_semantic` (`semantic_text`, découpage automatique)
- **Rerank** : `rerank_text` (`title` + `". "` + `meta_description`, dérivé à l'indexation)
- **Métadonnées (filtres et affichage)** : `url`, `url_host`, `publication_date`, `author` ; `url_path_dir1` sert au filtre `section` de l'outil multi-moteurs
- **Non utilisés par la recherche** : `links`, `url_port`, `url_scheme`, autres `url_path_dir*`, `last_crawled_at`

### Langue

Chaque source ne contient qu'une langue et l'index cible porte la langue dans
son nom (`-en-` / `-fr-`). L'indexation se fait donc **directement** dans
l'index de la langue, **sans détection de langue à l'indexation**. À la
requête, l'UI fixe la langue et l'index ; `lang=auto` (API directe seulement)
appelle `lang_ident_model_1`.

## 3. Fonctionnalités — 5 modes de recherche

Tous les modes sont disponibles en FR et en EN.

| Mode            | Description |
|-----------------|-------------|
| `bm25`          | Lexical : `multi_match` sur `title^3`, `meta_description^2`, `headings^2`, `body` |
| `bm25_rerank`   | BM25 puis cross-encoder sur `rerank_text`, fenêtre `rerank_window(size) = min(100, max(20, 3 × size))` |
| `semantic`      | Requête `semantic` sur `body_semantic` |
| `hybrid`        | RRF : BM25 + jambe sémantique, fenêtre `max(50, size)`, `rank_constant=60` |
| `hybrid_rerank` | RRF puis cross-encoder sur `rerank_text`, pool RRF `max(50, fenêtre de rerank)` |

Sur les index denses (e5, bge-m3), la jambe sémantique des modes `hybrid` et
`hybrid_rerank` est une requête `knn` à `k` explicite, pour fournir toute la
fenêtre de candidats (écarts §20). Le factory contient aussi `semantic_rerank`
(sémantique puis cross-encoder) et le choix du texte reranké (`title_meta`,
`firstp`, `maxp`), utilisés seulement par l'outil multi-moteurs
([`specs-search-multi-backend.md`](specs-search-multi-backend.md) §4.8) ; la
page `/elasticsearch` reste sur `rerank_text`.

### API

Entrée de `POST /api/search` : `query`, `lang` (`auto`/`en`/`fr`), `mode`,
`size`, `index` (doit correspondre à un pattern de `CRAWL_INDEX_{EN,FR}`, sinon
400), `filters` (facultatif : `author`, `url_host`, `years`), `debug`.

Sortie : hits `{id, title, url, snippet, score, publication_date, author,
semantic_snippets, rerank_score}`, plus `debug` si demandé.

Contrat complet, avec `/api/facets`, `/api/rag` et `/api/indices` :
[`themes/semantic_search/rest_api/API_DOCUMENTATION.md`](../themes/semantic_search/rest_api/API_DOCUMENTATION.md).

## 4. Choix techniques retenus

### Modèles

| Usage | Modèle | Endpoint | Hébergement |
|---|---|---|---|
| Sémantique EN (`crawl-semantic-en-*`) | ELSER v2 (sparse) | `elser-en` | nœud ML d'Elasticsearch |
| Sémantique FR (`crawl-semantic-fr-*`) | multilingual-E5-small (dense, 384) | `e5-multi` | nœud ML d'Elasticsearch |
| Sémantique EN et FR (`crawl-semantic-m3-*`) | BAAI/bge-m3 (dense, 1024) | `bge-m3` (service `openai`) | TEI `tei-embed`, `infer-host:8090` |
| Rerank EN et FR | BAAI/bge-reranker-v2-m3 | `rerank-en`, `rerank-fr` (service `hugging_face`) | TEI `tei-rerank`, `infer-host:8091` |
| Détection de langue (requête) | `lang_ident_model_1` | appel legacy `_infer` | nœud ML d'Elasticsearch |

Le prototype visait au départ des modèles 100 % natifs Elastic (ELSER, e5,
Elastic Rerank). Deux modèles sont sortis du cluster : un reranker multilingue
était nécessaire pour le français (§6), et le nœud ML d'Elasticsearch, sans
GPU, mettait ≈ 10 s à reranker une fenêtre de 30 contre ≈ 100 ms sur TEI
([écarts §12](etude-comparative-ecarts-moteurs.md#12-rerank--latence-delasticsearch)).
bge-m3 est aussi le modèle commun aux trois moteurs de l'outil multi-moteurs.

### Endpoints d'inférence

Définis dans `elasticsearch/inference-endpoints/` et installés par :

- `make crawl-setup-semantic` : `elser-en`, `e5-multi` (`num_allocations: 1`, `num_threads: 2`) ;
- `make crawl-setup-rerank` : `rerank-en`, `rerank-fr` ;
- `make crawl-setup-bge-m3` : `bge-m3`, puis les templates `crawl-*-semantic-m3`.

`num_threads` ne se modifie pas en place (`_inference/_update`) : passer par
`make crawl-reset-inference` puis refaire le setup. `make crawl-diagnosis`
vérifie que les endpoints requis par les index de `CRAWL_INDEX_{EN,FR}`
existent.

## 5. Architecture indices

| Pattern d'index | Template | `body_semantic` | Analyseur |
|---|---|---|---|
| `crawl-semantic-en-*` | `crawl-en-semantic-template` | `elser-en` | `english` |
| `crawl-semantic-fr-*` | `crawl-fr-semantic-template` | `e5-multi` | `french` |
| `crawl-semantic-m3-en-*` | `crawl-en-semantic-m3-template` | `bge-m3` (`bbq_hnsw`) | `english` |
| `crawl-semantic-m3-fr-*` | `crawl-fr-semantic-m3-template` | `bge-m3` (`bbq_hnsw`) | `french` |

Les templates assemblent les composants `crawler-settings`,
`crawler-mappings-{en,fr}` et `crawler-mappings-semantic[-m3]-{en,fr}`, et
posent `index.default_pipeline=rerank-text`. Les patterns `crawl-{en,fr}-*`
(minimal) et `crawl-ner-{en,fr}-*` existent aussi, hors recherche sémantique
(`elasticsearch/README.md`). Index présents au 2026-12-02 :
`crawl-semantic-m3-fr-elastic-blog-fr`, `crawl-semantic-fr-franceinfo-fr`,
`crawl-semantic-m3-fr-franceinfo-fr-2026-11`, `crawl-semantic-m3-en-rfi-en-2026-11`.

### Champs

- `title` : `text` (analyseur de la langue), sous-champ `.kw` keyword
- `body` : `text`, `copy_to: body_semantic`
- `body_semantic` : `semantic_text` (endpoint selon le pattern, tableau ci-dessus)
- `rerank_text` : `text` — `title` + `". "` + `meta_description`, dérivé par le pipeline `rerank-text`. Pas de `copy_to` : le `text_similarity_reranker` lit le texte dans le `_source`, où un champ alimenté par `copy_to` n'est pas stocké.
- `meta_description`, `headings` : `text`
- `url`, `url_host` : `keyword`
- `publication_date` : `date`
- `author` : `keyword` (multi-valeur)
- `last_crawled_at` : `date`

Les index du corpus de référence de l'outil multi-moteurs ont en plus
`rerank_firstp` (texte reranké FirstP), ajouté par l'ingestion de
`search_proxy` ([`specs-search-multi-backend.md`](specs-search-multi-backend.md) §4.8).

### Indexation

`make index INPUT=<dir> INDEX=<index>` indexe un corpus mono-langue dans
l'index choisi.

- Les embeddings sont calculés par `body_semantic` (`semantic_text`) à
  l'indexation ; pas de pipeline d'embedding ni de détection de langue.
- Le pipeline `rerank-text` (processor `script`, sans inférence) dérive
  `rerank_text` en une seule passe. Ordre : `make crawl-setup-semantic` (et
  `make crawl-setup-bge-m3` pour les index m3) **avant** `make index`.
- Pour un index créé avant ce câblage : `make crawl-backfill-rerank-text`
  (`_update_by_query`, qui relance l'inférence `semantic_text` : à réserver
  à un rattrapage ponctuel).
- Les champs d'échafaudage du crawler ne sont pas indexés (`"dynamic": false`)
  mais restent dans `_source`.

## 6. Limitations connues à documenter

### Rerank FR

Elastic Rerank (`.rerank-v1`) est entraîné surtout en anglais. Le français a
donc pris `BAAI/bge-reranker-v2-m3`, d'abord importé par Eland sur le nœud ML :
modèle long contexte (8192 tokens), ≈ 6 à 12 s par document sur les `body`
entiers en CPU. Ré-import à 512 tokens, puis rerank sur le champ court
`rerank_text`, l'ont ramené sous la limite de 30 s. Depuis le 2026-11-29, EN et
FR utilisent ce même modèle servi par TEI (≈ 100 ms) : la limite n'a plus cours
(détail dans « Avancement » et
[écarts §12](etude-comparative-ecarts-moteurs.md#12-rerank--latence-delasticsearch)).

### Asymétrie ELSER (sparse) vs E5 (dense)

Les scores et la qualité ne sont pas strictement comparables entre
`crawl-semantic-en-*` (ELSER) et `crawl-semantic-fr-*` (e5). À mentionner dans
toute analyse de résultats. Les index `crawl-semantic-m3-*` utilisent bge-m3
dans les deux langues.

### E5-small

Modèle léger choisi pour le mono-nœud. Qualité FR correcte mais perfectible ;
bge-m3 (index m3) est l'alternative en service.

## 7. Impact cluster mono-node (tous rôles : master/data/ingest/ml)

### Pré-requis matériel minimal (dev)

- **RAM machine** : 16 Go (24 Go recommandé)
- **CPU** : 4 cœurs minimum (8 recommandé, l'indexation ELSER est limitée par le CPU)
- **Disque** : 10 Go libres pour le blog seul ; les corpus de presse en demandent bien plus
- **GPU** : non requis par Elasticsearch ; TEI (bge-m3, reranker) tourne sur un hôte GPU séparé

### Allocation suggérée

- Heap JVM Elasticsearch : 4 Go (`-Xms4g -Xmx4g`)
- ML node memory : laisser Elasticsearch gérer, prévoir 3 Go disponibles hors heap
- OS + cache disque : reste

### Modèles en RAM simultanément (nœud ML)

- ELSER v2 : ~2 Go
- multilingual-E5-small : ~500 Mo
- lang_ident : négligeable (~10 Mo)
- **Total ML : ~2,5 Go** (bge-m3 et le reranker sont hors du cluster)

Budget de processeurs ML : la somme des `num_threads` des déploiements doit
tenir dans les 16 processeurs alloués au nœud.

### Licence

Le déploiement de modèles ML requiert une **licence Trial, Platinum ou
Enterprise**. En dev : trial 30 jours (`POST /_license/start_trial?acknowledge=true`) ;
réinitialisation à l'expiration :
[`memo-elasticsearch-licence-reset.md`](memo-elasticsearch-licence-reset.md).

### Performance attendue

- Indexation : 50–150 ms/doc en CPU (ELSER), goulot principal
- Requête BM25 : < 20 ms
- Requête semantic : 50–150 ms (inférence de la requête incluse)
- Requête hybrid : 80–200 ms
- Rerank (TEI, champ court `rerank_text`) : ≈ 100 ms pour une fenêtre de 30

### Risques mono-node

- Pas de tolérance aux pannes (acceptable en dev).
- Contention si indexation et requêtes en parallèle : éviter l'indexation pendant les démos.
- Les circuit breakers ML peuvent se déclencher si plusieurs modèles sont sollicités en rafale : surveiller `_cat/ml/trained_models` et `_nodes/stats/ml`.

## 8. Stack applicative

- **Elasticsearch** 9.4.1 (`docker.elastic.co/elasticsearch/elasticsearch:${ES_VERSION}`) + Kibana, `docker-compose.yml`
- **Backend** : `search_api` (FastAPI, port 8001), `themes/semantic_search/rest_api/`
- **Frontend** : `search_ui` (Flask, port 5001), `themes/semantic_search/web/` — page `/elasticsearch`
- **Indexation** : `make index` (`shared/indexer/`), crawl et post-traitement par les cibles `crawl-*`
- **Inférence externe** : stack `llamacpp/` (TEI `tei-embed` et `tei-rerank`, llama.cpp pour le RAG)
- Démarrage : `make up-dev-search` ; voir le [README](../README.md)

## 9. Hors périmètre

- Recherche produits, similarité, personnalisation, signaux business.
- Tolérance aux pannes, scaling, sécurité de production.
- L'évaluation quantitative, hors périmètre v1, est reprise par l'outil
  multi-moteurs (lot 5, [`specs-search-multi-backend.md`](specs-search-multi-backend.md) §4.6).

## Annexe — Snippets de requêtes par mode

### bm25
```json
{
  "retriever": {
    "standard": {
      "query": {
        "multi_match": {
          "query": "<q>",
          "fields": ["title^3", "meta_description^2", "headings^2", "body"],
          "type": "best_fields"
        }
      }
    }
  }
}
```

### bm25_rerank
```json
{
  "retriever": {
    "text_similarity_reranker": {
      "retriever": { "standard": { "query": { "multi_match": { "...": "..." }}}},
      "field": "rerank_text",
      "inference_id": "rerank-en",
      "rank_window_size": 30
    }
  }
}
```

### semantic
```json
{
  "retriever": {
    "standard": {
      "query": {
        "semantic": { "field": "body_semantic", "query": "<q>" }
      }
    }
  }
}
```

### hybrid (RRF, index dense)
```json
{
  "retriever": {
    "rrf": {
      "retrievers": [
        { "standard": { "query": { "multi_match": {
            "query": "<q>", "fields": ["title^3", "meta_description^2", "headings^2", "body"]}}}},
        { "standard": { "query": { "knn": {
            "field": "body_semantic", "k": 50,
            "query_vector_builder": { "text_embedding": { "model_text": "<q>" }}}}}}
      ],
      "rank_window_size": 50,
      "rank_constant": 60
    }
  }
}
```

Sur un index sparse (ELSER), la jambe sémantique reste la requête `semantic`.
