# Prototype moteur de recherche — Blog Elastic FR/EN

> **Cible** : Claude Code
> **Stack** : Elasticsearch **9.4.1** mono-node (tous rôles), modèles ML natifs Elastic.

## 1. Objectif

Démontrer 4 stratégies de recherche sur un corpus d'articles de blog Elastic bilingue (FR + EN), avec API (et optionnellement UI) permettant la comparaison des stratégies.

## Statut et avancement

> Document vivant : mis à jour après **chaque demande traitée**
> (cf. règle mémoire projet `feedback-spec-plan-update`).
>
> Dernière mise à jour : 2026-05-25 — `feat_semantic_search` @ 62f10e7
>
> **Priorité des dettes `followups-out-of-scope`** : les items archivés
> comme « hors périmètre » sont **différés par défaut, non prioritaires** ;
> on ne les traite que lorsqu'un point devient **critique pour faire avancer
> un plan** (décision explicite). Exemple : le déblocage serveur de
> `bm25_rerank` FR ci-dessous a été traité en exception car critique.

### Avancement
- Mode `bm25` (FR/EN) : **livré** — `themes/semantic_search/modules/nlp_semantic_search/bm25.py` (`multi_match` sur `title^3, meta_description^2, headings^2, body`).
- Mode `semantic` (EN ELSER / FR E5) : **livré** — `semantic.py` (clause `semantic` sur `body_semantic`, inference auto via `semantic_text`).
- Mode `hybrid` (RRF) : **livré** — `hybrid.py` (`retriever.rrf` BM25 + semantic, `rank_window_size=50`, `rank_constant=60`).
- Mode `bm25_rerank` EN : **livré** — `bm25_rerank.py` (`text_similarity_reranker`, `inference_id=rerank-en`, `rank_window_size=10`). La réduction de la fenêtre (50→10) a aussi fait passer le rerank EN de ≈ 29,7 s à ≈ 6,5 s.
- Mode `bm25_rerank` FR : **livré / fonctionnel** — endpoint `rerank-fr` (BAAI/bge-reranker-v2-m3) répond 200 en ≈ 15–17 s (à chaud), sous la limite serveur ES de 30 s. **Cause racine identifiée** (mesurée, pas supposée) : le modèle était importé avec `max_sequence_length: 8192` et notait les `body` d'articles entiers (4,7k–26,7k caractères) → ≈ 6–12 s/doc en CPU ; ni `num_threads` ni la réduction de fenêtre seuls ne suffisaient. **Déblocage serveur appliqué** : (1) ré-import Eland avec `--max-model-input-length 512` (troncature `truncate:second` du body à ≈ 512 tokens → ≈ 1,5 s/doc) ; (2) `rerank-fr` recréé à `num_threads=4` (après arrêt du déploiement orphelin `baai__bge-reranker-v2-m3` créé par `--start`, et du défaut inutilisé `.elser-2-elasticsearch`, pour tenir le budget ML 16/16) ; (3) `RERANK_WINDOW` 50→10. Caveat : la **toute première** inférence après (re)déploiement (chargement/JIT du modèle) dépasse 30 s et échoue une fois ; les requêtes suivantes passent (cf. [[rerank-fr-client-timeout]]).
- Infra : **livré** — `docker-compose.yml` services `search_api` (FastAPI, 8001) + `search_ui` (Flask proxy, 5001) ; index templates `blog-en`/`blog-fr` (`elasticsearch/index-templates/`) + composants (`elasticsearch/components/blog-*`) ; 4 endpoints d'inférence (`elasticsearch/inference-endpoints/{elser-en,e5-multi,rerank-en,rerank-fr}.json`) installés via `make blog-setup` (`elasticsearch/scripts/setup-blog-stack.sh`), déployés à `num_threads=4` chacun (budget ML 16/16, après arrêt du défaut inutilisé `.elser-2-elasticsearch` et de l'orphelin `baai__bge-reranker-v2-m3`) ; le reranker FR est ré-importé via le service `eland` avec `--max-model-input-length 512 --clear-previous` (plus de `--start`, qui créait un déploiement orphelin) ; cibles `blog-setup-templates`, `blog-setup-rerank-fr`, `blog-setup-inference`, `blog-status`, `blog-reset`, `blog-reset-inference`.
- Indexation : **livré** — indexation directe par langue (pas de pipeline) via `make index INPUT=<dir> INDEX=blog-{en|fr}` ; sanity-check `themes/semantic_search/scripts/normalize_blog_input.py`.
- API : **livré** — `themes/semantic_search/rest_api/rest_api.py` (`POST /api/search`, `/api/health`) + `search_router.py` (dispatch via `NlpSemanticSearchFactory`, détection langue `auto` via `lang_ident_model_1` en mode legacy `_ml/trained_models/.../_infer`). Client ES construit avec `request_timeout=60` (`_build_es_client()`) — lève le plafond client de 10 s (nécessaire mais pas suffisant seul pour le rerank). Les 8 combos (`bm25`/`semantic`/`hybrid`/`bm25_rerank` × EN/FR) répondent 200 avec hits ; modes rapides < 500 ms, rerank EN ≈ 6,5 s, rerank FR ≈ 15–17 s (cf. [[rerank-fr-client-timeout]]).
- UI : **livré** — `themes/semantic_search/web/search_bp.py` (Flask blueprint proxy `/api/search-proxy` → FastAPI) + template `web/templates/index.html` (comparaison de modes côte-à-côte).

### Reste à faire
- Lisser le **cold-start** du reranker FR : la première inférence après (re)déploiement de `rerank-fr` dépasse 30 s (chargement/JIT du modèle) et échoue une fois avant que les requêtes ne passent. Piste : requête de préchauffage (warmup) à la fin de `make blog-setup-rerank-fr`. Caveat documenté, non bloquant. Cf. [[rerank-fr-client-timeout]].
- Migrer `_detect_lang` vers l'Inference API moderne (`POST /_inference/text_classification/lang-ident`) au lieu de l'appel legacy `_ml/trained_models/lang_ident_model_1/_infer` ; brancher `lang-ident.json` dans `setup-blog-stack.sh` (cf. [[followups-out-of-scope]] §3).
- Évaluation quantitative (nDCG, recall) avec un set de jugements — déclaré hors v1 dans §10, à reclasser quand jugé prioritaire.

### Prochaine étape
- Migrer `_detect_lang` vers l'Inference API moderne (`POST /_inference/text_classification/lang-ident`) ; brancher `lang-ident.json` dans `setup-blog-stack.sh` (cf. [[followups-out-of-scope]] §3).

## 2. Données

### Source

Articles de blog Elastic au format JSON (crawl existant). Exemple de document :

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

- **Recherche full-text** : `title`, `body`, `meta_description`, `headings`
- **Recherche sémantique** : `body` (chunking automatique par `semantic_text`)
- **Métadonnées (filtres + affichage)** : `url`, `url_host`, `publication_date`, `author`
- **Ignorés** : `links`, `url_port`, `url_scheme`, `url_path_dir*`, `last_crawled_at`

### Langue

Chaque répertoire source ne contient que des documents d'une seule langue et
l'index cible est déjà typé par langue. L'indexation se fait donc **directement**
dans `blog-en` ou `blog-fr` (`make index INPUT=<dir> INDEX=blog-{en|fr}`), **sans
détection de langue à l'ingest**. Le modèle natif ES `lang_ident_model_1` n'est
utilisé qu'à la **requête** pour router la recherche (voir §6 de l'API).

## 3. Fonctionnalités — 4 modes de recherche

| Mode            | Description                                          | Couvert FR | Couvert EN |
|-----------------|------------------------------------------------------|------------|------------|
| `bm25`          | Lexical pur, multi_match sur title/body/headings     | ✓          | ✓          |
| `bm25_rerank`   | BM25 puis rerank cross-encoder                       | ✓ (voir §6)| ✓          |
| `semantic`      | Sémantique seule via `semantic_text`                 | ✓ (E5)     | ✓ (ELSER)  |
| `hybrid`        | RRF : BM25 + semantic                                | ✓          | ✓          |

### API attendue

Entrée : `query`, `lang` (auto/en/fr), `mode`, `size`, `filters` (facultatif : `author`, `publication_date` range, `url_host`).

Sortie : liste de hits `{id, title, url, snippet, score, publication_date, author}`.

## 4. Choix techniques retenus (modèles 100% natifs Elastic)

### Modèles

- **EN sémantique** : ELSER v2 — sparse embeddings
- **FR sémantique** : multilingual-E5-small (`.multilingual-e5-small`) — dense embeddings
- **EN rerank** : Elastic Rerank (`.rerank-v1`)
- **FR rerank** : voir §6 (limitation)
- **Détection langue (à la requête uniquement)** : `lang_ident_model_1`

### Inference endpoints à créer

```
PUT _inference/sparse_embedding/elser-en
PUT _inference/text_embedding/e5-multi          (model .multilingual-e5-small)
PUT _inference/rerank/rerank-en                 (model .rerank-v1)
```

Tous avec `num_allocations: 1`, `num_threads: 2` (mono-node dev multi-cœur). Pour modifier ces valeurs, éditer les JSON dans `elasticsearch/inference-endpoints/`. `make blog-setup-templates` détecte les endpoints existants et appelle `_update` ; un bump de `num_threads` peut nécessiter `make blog-reset-inference` puis re-setup (limitation de l'API `_update`).

> Note ES 9.4 : les modèles ELSER, E5 multilingue et Elastic Rerank sont fournis nativement et téléchargés à la demande lors du `PUT _inference/...`. Aucune importation Eland nécessaire.

## 5. Architecture indices

### `blog-en`

- `title` : `text`, analyzer `english`, sous-champ `.kw` keyword
- `body` : `text`, analyzer `english`, `copy_to: body_semantic`
- `body_semantic` : `semantic_text`, `inference_id: elser-en`
- `meta_description` : `text`, analyzer `english`
- `headings` : `text`, analyzer `english`
- `url`, `url_host` : `keyword`
- `publication_date` : `date`
- `author` : `keyword` (multi-valeur)
- `last_crawled_at` : `date`

### `blog-fr`

Identique mais analyzer `french` et `inference_id: e5-multi`.

### Indexation directe par langue

Pas de pipeline d'ingest. Chaque corpus mono-langue est indexé directement dans
`blog-en` ou `blog-fr` via `make index INPUT=<dir> INDEX=blog-{en|fr}`.

- Les embeddings (ELSER / E5) sont générés automatiquement par le champ
  `body_semantic` (`semantic_text`) au moment de l'indexation.
- Les champs d'échafaudage du crawler (`links`, `url_port`, `url_scheme`,
  `url_path_dir*`, …) ne sont pas indexés grâce à `"dynamic": false` dans le
  mapping commun ; ils restent disponibles dans `_source`.

## 6. Limitations connues à documenter

### Rerank FR

Elastic Rerank est entraîné principalement anglais. Le mode `bm25_rerank` côté FR
a donc retenu l'**option B** (ci-dessous) ; l'option A reste le repli documenté.

- **B (retenue, livrée)** : importer `BAAI/bge-reranker-v2-m3` via Eland (sort du
  périmètre "tout natif Elastic"). **Contrainte CPU** : ce modèle est long-contexte
  (`max_sequence_length` par défaut = 8192) ; sur les `body` d'articles entiers il
  prend ≈ 6–12 s/doc en CPU, ce qui dépasse la limite serveur ES de 30 s pour une
  fenêtre utile. Mitigation appliquée : ré-import avec `--max-model-input-length 512`
  (≈ 1,5 s/doc), `num_threads=4` et `RERANK_WINDOW=10` → ≈ 15–17 s à chaud.
- **A (repli)** : désactiver `bm25_rerank` côté FR, l'UI/API renvoie une erreur ou
  grise le mode. À réactiver si la latence/cold-start redevient bloquante.

### Asymétrie ELSER (sparse) vs E5 (dense)

Les scores et la qualité ne sont pas strictement comparables entre `blog-en` et `blog-fr`. À mentionner dans toute analyse de résultats.

### E5-small

Modèle léger choisi pour le mono-node. Qualité FR correcte mais perfectible — montée vers `.multilingual-e5-large` envisageable si RAM dispo.

## 7. Impact cluster mono-node (tous rôles : master/data/ingest/ml)

### Pré-requis matériel minimal (dev)

- **RAM machine** : 16 Go (24 Go recommandé)
- **CPU** : 4 cores minimum (8 recommandé, l'ingest ELSER est CPU-bound)
- **Disque** : 10 Go libres
- **GPU** : non requis

### Allocation suggérée

- Heap JVM ES : 4 Go (`-Xms4g -Xmx4g`)
- ML node memory : laisser ES gérer, prévoir 6 Go disponibles hors heap
- OS + cache disque : reste

### Modèles en RAM simultanément

- ELSER v2 : ~2 Go
- multilingual-E5-small : ~500 Mo
- Elastic Rerank : ~500 Mo
- lang_ident : négligeable (~10 Mo)
- **Total ML : ~3 Go**

### Licence

Le déploiement de modèles ML requiert une **licence Trial, Platinum ou Enterprise**. Activer la trial 30 jours en dev :

```
POST /_license/start_trial?acknowledge=true
```

### Performance attendue

- Ingest : 50–150 ms/doc en CPU (ELSER), goulot principal
- Pour 1000 articles : 10–30 min d'ingest
- Query BM25 : < 20 ms
- Query semantic : 50–150 ms (inférence query incluse)
- Query hybrid : 80–200 ms
- Query bm25_rerank (`rank_window_size=10`, CPU) : EN ≈ 6,5 s, FR ≈ 15–17 s à chaud (cross-encoder lourd ; cf. §6)

### Risques mono-node

- Pas de tolérance panne (acceptable en dev).
- Contention si ingest + query en parallèle → désactiver l'ingest pendant les démos.
- Circuit breakers ML peuvent se déclencher si plusieurs modèles requis en burst → surveiller `_cat/ml/trained_models` et `_nodes/stats/ml`.

## 8. Stack applicative attendue

Pas imposée, à proposer par Claude Code. Suggestion minimale :

- **ES** : 9.4.1 (image officielle `docker.elastic.co/elasticsearch/elasticsearch:9.4.1`)
- **Backend** : Python (FastAPI) ou Node — proxy vers ES, expose `/search?q=...&mode=...&lang=...`
- **Frontend** : page HTML/JS simple avec sélecteur de mode et affichage côte-à-côte (comparaison de modes) — optionnel
- **Loader** : script d'ingestion des JSON via `_bulk` directement dans `blog-en` / `blog-fr` (pas de pipeline)

## 9. Livrables attendus

1. `docker-compose.yml` : ES 9.4.1 mono-node (+ Kibana optionnel).
2. Script setup : activation trial, déploiement modèles, création endpoints, ingest pipeline, mappings.
3. Script loader : ingestion d'un répertoire de JSON (un fichier par article ou NDJSON).
4. Backend exposant l'API de recherche unifiée (un endpoint, paramètre `mode`).
5. (Optionnel) UI minimale de comparaison.
6. README : démarrage, activation trial, exemples curl pour chaque mode, commandes de vérification (status des modèles, count par index, latence).

## 10. Hors périmètre (v1)

- Recherche produits, similarité, reranking FR avancé.
- Personnalisation, signaux business.
- Évaluation quantitative (nDCG, recall) — à ajouter en v2 avec un set de jugements.
- Tolérance de panne, scaling, sécurité production.

## Annexe — Snippets de requêtes par mode

### bm25
```json
{
  "retriever": {
    "standard": {
      "query": {
        "multi_match": {
          "query": "<q>",
          "fields": ["title^3", "headings^2", "body"],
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
      "field": "body",
      "inference_id": "rerank-en",
      "rank_window_size": 10,
      "min_score": 0.3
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

### hybrid (RRF)
```json
{
  "retriever": {
    "rrf": {
      "retrievers": [
        { "standard": { "query": { "multi_match": {
            "query": "<q>", "fields": ["title^3", "headings^2", "body"]}}}},
        { "standard": { "query": {
            "semantic": { "field": "body_semantic", "query": "<q>" }}}}
      ],
      "rank_window_size": 50,
      "rank_constant": 60
    }
  }
}
```
