# ElasticStack NLP Lab

> Laboratory combining Elasticsearch and NLP: web crawling, document enrichment (Named Entity Recognition, keywords extraction), semantic search and RAG — with a multi-engine comparison tool (Elasticsearch, OpenSearch, Solr).

Author: Dominique Béjean — dominique.bejean@eolya.fr

Related articles:
- [Elastic Open Web Crawler](https://www.eolya.fr/elastic-open-web-crawler/)
- [Extraction d'entités nommées pour une indexation dans Elasticsearch ou Solr](https://www.eolya.fr/extraction-dentites-nommees-pour-une-indexation-dans-elasticsearch-ou-solr/)

---

## Overview

The lab covers **two perimeters** that share the same input data and the same
Elasticsearch cluster, but no application code.

### 1. Enrichment — `themes/enrichment/`

Extracts structured information from crawled pages **before indexing**:

- **Named entities** (persons, organisations, places…) with several backends:
  spaCy, Transformers, Flair, spaCy-LLM, or a model deployed in Elasticsearch.
- **Keywords**: KeyBERT, KeyLLM, TextRank.

Exposed three ways: a REST API (`rest_api`, port 8002), a demo UI (`web_app`,
port 5000), and batch scripts that enrich the crawler output. The results land
in the `crawl-ner-*` indices; the in-cluster variant uses the `crawler-ner`
ingest pipeline.

### 2. Semantic search & RAG — `themes/semantic_search/`, `themes/search_proxy/`

Prototypes retrieval over the same crawled corpus (bilingual EN/FR):

- **`semantic_search`**: search API (`search_api`, port 8001) and comparison
  UI (`search_ui`, port 5001).
  - 5 retrieval modes: `bm25`, `semantic`, `hybrid` (RRF), `bm25_rerank`,
    `hybrid_rerank`.
  - Facets, and **RAG** answer generation through an OpenAI-compatible LLM.
  - Indices: `crawl-semantic-*`.
- **`search_proxy`**: runs the same scenarios on **Elasticsearch,
  OpenSearch and Solr**, using each engine's native features, and compares the
  results side by side (Solr: native one-vector-per-document `solr` and
  application-chunked fallback `solr-chunks`). Two front-ends: a CLI, and the
  **`/compare` page** of the search UI (approaches of one engine, or engines for
  one approach, optional rerank with a tunable window and a choice of reranked
  text — title + meta description, FirstP or MaxP — author / section / year
  preselection, per-search debug, RAG on each result list) backed by the
  `/api/proxy/*` routes of `search_api`. Reference corpora, identical in the
  four engines (checked by `search-proxy check`): `elastic-blog-fr`,
  `franceinfo-fr-2026-11` (84,908 articles) and `rfi-en-2026-11` (RFI
  English, 96,945 articles), indices `crawl-semantic-m3-{lang}-<corpus>`. See
  [`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md).

**What the two perimeters share:**

- the input data chain: crawler → `shared/post_process` → `data/output-clean/`
  → `shared/indexer` ;
- the Elasticsearch cluster, its base mappings and its ML processor budget ;
- the Docker image, the Makefile and `config.py`.

Search does not use the extracted entities or keywords (yet).

### Role of the llama.cpp stack — `llamacpp/`

A **separate compose project** that hosts the model servers needed by the
**search perimeter only**. The enrichment models run in-process or inside
Elasticsearch. The stack runs on this machine or on a remote GPU host:

- **Generation LLM** for RAG: llama.cpp (`llama-server`, 8080), with an Open
  WebUI chat front-end on port 3000.
- **`tei-embed`** (8090): BAAI/bge-m3 embeddings, used by:
  - the Elasticsearch `bge-m3` inference endpoint ;
  - the OpenSearch connector ;
  - Solr text-to-vector.
- **`tei-rerank`** (8091): BAAI/bge-reranker-v2-m3 cross-encoder, used by the
  Elasticsearch `rerank-fr` / `rerank-en` endpoints (`hugging_face` service), the
  OpenSearch rerank processor and as Solr's fallback.
- GPU-dependent settings (TEI GPU image, batch size, all-GPU mode) come from a
  profile in `llamacpp/gpu-profiles/`, picked from the host's GPU (`nvidia-smi`).
  On the 16 GB GPU host (`laumou`) it makes `make -C llamacpp llamacpp-up` run
  llama.cpp and both TEI services on the GPU at once (no index/search switch);
  see [`llamacpp/README.md`](llamacpp/README.md).

The main stack reaches it through the name **`infer-host`**. The `dns-infer`
container resolves it either to the local Docker gateway or to the remote GPU
host (`make infer-local` / `make infer-remote`).

### Services and relations

```mermaid
flowchart LR
  subgraph DATA["Data chain (one-shot jobs)"]
    crawler["Elastic Open Crawler<br/>crawler/crawl.sh"] --> raw[("data/output")]
    raw --> pp["crawler_post_process"] --> clean[("data/output-clean")]
  end

  subgraph MAIN["Main stack — docker-compose.yml (network labs-net)"]
    subgraph ENR["Enrichment"]
      web_app["web_app :5000<br/>Flask demo"] --> rest_api["rest_api :8002<br/>NER + keywords API"]
    end
    subgraph SRCH["Semantic search & RAG"]
      search_ui["search_ui :5001<br/>comparison UI"] --> search_api["search_api :8001<br/>search + RAG API"]
      proxy["search_proxy CLI"]
    end
    runner["runner (profile runner)<br/>batch NER / keywords, indexer"]
    eland["eland (profile tools)<br/>model import"]
    kibana["kibana :5601"]
    es[("elasticsearch :9200")]
    os[("opensearch :9201<br/>make up-dev-proxy")]
    osd["opensearch-dashboards :5602"]
    solr[("solr :8983<br/>make up-dev-proxy")]
    dns["dns-infer<br/>resolves infer-host"]
  end

  subgraph AI["llama.cpp stack — llamacpp/docker-compose.yml (local or remote GPU host)"]
    llm["LLM server<br/>llamacpp :8080"]
    webui["open-webui :3000"]
    tei["tei-embed :8090<br/>bge-m3"]
    teir["tei-rerank :8091<br/>bge-reranker-v2-m3"]
  end

  clean --> runner
  clean --> proxy
  runner -->|"index crawl-ner-* / crawl-semantic-*"| es
  rest_api -->|"NER backend 'elasticsearch'"| es
  eland -->|"NER / reranker models"| es
  kibana --> es
  osd --> os
  search_api --> es
  search_api -->|"RAG generation"| llm
  search_api -->|"/api/proxy/* (page /compare)"| os
  search_api -->|"/api/proxy/*"| solr
  proxy --> es
  proxy --> os
  proxy --> solr
  es -->|"bge-m3 endpoint"| tei
  os --> tei
  os --> teir
  solr --> tei
  proxy -.->|"Solr fallbacks: chunks, rerank"| tei
  proxy -.-> teir
  webui --> llm
  dns -.->|"infer-host"| AI
```

Arrows labelled with model servers go through `infer-host`. OpenSearch and
Solr are behind compose profiles: only `make up-dev-proxy` /
`make up-prod-proxy` start them, and `make down` stops the whole main stack.
The AI stack (`llamacpp/`) is separate: `up-*` and `down` only print a reminder
(`make -C llamacpp llamacpp-up` / `make -C llamacpp down`).

---

## Components

- **REST API** (`themes/enrichment/rest_api/`, FastAPI, port 8002) — NER + Keywords endpoints, grouped under the Swagger tags `enrichment:ner` and `enrichment:keywords`
- **Sample Web App** (`themes/enrichment/sample_web_app/`, Flask, port 5000) — interactive demo UI with NER and Keywords tabs
- **NLP modules per sub-theme** (`themes/enrichment/{ner,keywords}/modules/`) — factory-based libraries (SpaCy, Transformers, Flair, KeyBERT, KeyLLM, …)
- **Batch scripts per sub-theme** (`themes/enrichment/{ner,keywords}/scripts/`) plus generic scripts under `shared/` (post-processing, Elasticsearch indexer)
- **Semantic Search prototype** (`themes/semantic_search/`) — bilingual EN/FR blog search demo with 5 retrieval modes (`bm25`, `bm25_rerank`, `semantic`, `hybrid`, `hybrid_rerank`) + RAG. Search API on port 8001, comparison UI on port 5001.
- **search_proxy** (`themes/search_proxy/`) — multi-engine test CLI (Elasticsearch, OpenSearch, Solr), native features of each engine
- **Elasticsearch + Kibana** — included in the main `docker-compose.yml`; **OpenSearch + Solr** in the `docker-compose.search-proxy.yml` overlay
- **llama.cpp stack** (`llamacpp/`) — separate compose project: LLM servers for RAG + TEI embedding / rerank servers (see Overview)

## Project structure

```
ElasticStack_ia/labs/
├── themes/                              # One folder per thematic family
│   ├── enrichment/                      # Family: enrich documents (NER + Keywords)
│   │   ├── ner/                         # Sub-theme: Named Entity Recognition
│   │   │   ├── modules/nlp_ner/         # SpaCy, Transformers, Flair, SpaCy-LLM, Elasticsearch
│   │   │   │   ├── base_nlp_ner.py
│   │   │   │   ├── factory.py
│   │   │   │   ├── spacy.py
│   │   │   │   ├── transformers.py
│   │   │   │   ├── flair.py
│   │   │   │   ├── spacy_llm.py
│   │   │   │   └── elasticsearch.py
│   │   │   ├── api/ner_router.py        # FastAPI router mounted by the REST shell
│   │   │   ├── web/ner_bp.py            # Flask blueprint + model cache for the Web UI
│   │   │   ├── scripts/                 # Batch: crawler_post_process_ner.py, ner_extraction_quality.py
│   │   │   └── tests/                   # NER comparison test fixtures + results
│   │   │
│   │   ├── keywords/                    # Sub-theme: Keywords extraction
│   │   │   ├── modules/nlp_keywords/    # KeyBERT, KeyLLM, TextRank, SpaCy
│   │   │   │   ├── base_nlp_keywords.py
│   │   │   │   ├── factory.py
│   │   │   │   ├── keybert.py
│   │   │   │   ├── keyllm.py
│   │   │   │   ├── textrank.py
│   │   │   │   └── spacy.py
│   │   │   ├── api/keywords_router.py
│   │   │   ├── web/keywords_bp.py
│   │   │   ├── scripts/                 # Batch: crawler_post_process_keywords.py, test_keybert_keyllm.py
│   │   │   └── tests/
│   │   │
│   │   ├── rest_api/                    # FastAPI shell wiring NER + Keywords routers
│   │   │   ├── rest_api.py
│   │   │   ├── models.py
│   │   │   ├── requirements.txt
│   │   │   ├── API_DOCUMENTATION.md
│   │   │   └── POSTMAN_SETUP.md
│   │   ├── sample_web_app/              # Flask shell registering NER + Keywords blueprints
│   │   │   ├── app.py
│   │   │   └── templates/index.html
│   │   ├── start_rest_api.py            # Entry-point for the enrichment REST API
│   │   └── start_web_app.py             # Entry-point for the enrichment Web UI
│   │
│   ├── semantic_search/                 # Family: bilingual blog search prototype (5 modes)
│   │   ├── modules/nlp_semantic_search/ # bm25 / bm25_rerank / semantic / semantic_rerank / hybrid / hybrid_rerank retrievers
│   │   ├── rest_api/                    # FastAPI app (port 8001) + search_router + models
│   │   │   ├── rest_api.py
│   │   │   ├── search_router.py
│   │   │   ├── proxy_router.py          # /api/proxy/* : multi-engine search + RAG (search_proxy adapters, page /compare)
│   │   │   ├── models.py
│   │   │   ├── requirements.txt
│   │   │   └── API_DOCUMENTATION.md
│   │   ├── sample_web_app/app.py        # Flask shell that registers search_bp
│   │   ├── web/search_bp.py             # Blueprint + comparison page + /api/search-proxy
│   │   ├── web/templates/index.html     # Elasticsearch-only search page /elasticsearch (5 modes, facets)
│   │   ├── web/templates/compare.html   # Multi-engine comparison page / (formerly /compare; Elasticsearch / OpenSearch / Solr)
│   │   ├── web/templates/_rag_*.html    # RAG options / rendering partials shared by both pages
│   │   └── scripts/normalize_blog_input.py  # Quick sanity check of crawler output
│   │
│   └── search_proxy/                    # Family: multi-engine (Elasticsearch / OpenSearch / Solr) test tool
│       ├── backends/                    # SearchBackend interface + es / os / solr adapters (native features + declared fallbacks)
│       ├── cli.py                       # python -m themes.search_proxy setup|ingest|query|compare|check
│       ├── check.py                     # diff_ids: same document ids in every engine and in the source folder (check)
│       ├── rag.py                       # build_passages: RAG passages read through backend.fetch
│       ├── tests/                       # pytest without engines: python -m pytest themes/search_proxy/tests
│       └── poc/                         # poc-solr.sh, poc-opensearch.sh (lot 1, PASS/FAIL), knn-recall-solr.py (rappel kNN vs exact)
│
├── shared/                              # Generic infrastructure shared across families
│   ├── post_process/crawler_post_process.py   # Generic crawler post-processing
│   ├── indexer/elasticsearch_indexer.py       # Generic Elasticsearch bulk indexer
│   └── helpers/                               # Common helpers
│
├── crawler/                             # Elastic Open Crawler config + launcher (image built by make crawler-image)
├── elasticsearch/                       # Composable Elasticsearch templates + ingest pipelines + inference
│   ├── components/                      # Reusable component templates (crawler-settings, crawler-mappings-{en,fr,ner,semantic-en,semantic-fr})
│   ├── index-templates/                 # crawl-{en,fr}[-ner|-semantic]-template (6 patterns crawl-…-*)
│   ├── inference-endpoints/             # elser-en, e5-multi, rerank-en, rerank-fr, lang-ident
│   ├── pipelines/                       # crawler-ner.json, rerank-text.json
│   ├── scripts/setup-{minimal,ner,semantic}-stack.sh  # Per-feature bootstrap (+ shared lib.sh)
│   └── README.md                        # Install order + curl commands
├── opensearch/                          # search_proxy : ml-commons connectors (TEI bge-m3, TEI reranker)
├── solr/                                # search_proxy : configset search-proxy (Solr 10.1) + model store bge-m3
├── elastic-start-local/                 # Standalone Elasticsearch/Kibana stack (kept for reference)
├── data/                                # Input / processed data (gitignored)
├── docs/                                # Architecture references and illustrations (archives/ : obsolete documents ; prospective/ : studies for future projects)
│
├── config.py                            # Centralized Python path wiring for themed modules
├── requirements-batch.txt               # Dependencies for batch scripts (NER + Keywords)
│
├── Dockerfile                           # Multi-stage image (base → deps → dev / prod)
├── docker-compose.yml                   # Base services (Elasticsearch, Kibana, rest_api, web_app, runner)
├── docker-compose.dev.yml               # Dev overrides (hot-reload, code mounted)
├── docker-compose.prod.yml              # Prod overrides (healthchecks, restart policy)
├── Makefile                             # Stack lifecycle + scripted batch commands
├── .env.example                         # Template for required environment variables
└── REFERENCE_GUIDE.md                   # Detailed Docker + pipelines usage guide
```

> **Architecture by thematic family.** Each family (`enrichment`, `semantic_search`, `search_proxy`) is self-contained under `themes/<family>/`. Adding a new family is mostly a matter of copying a sub-folder layout; only `shared/` and the root infrastructure (compose, Makefile, `config.py`) are cross-cutting. One deliberate exception: `search_proxy` reuses the `semantic_search` retrievers for its Elasticsearch adapter.

> **Note** — `elastic-start-local/` is kept as-is for standalone usage. The main `docker-compose.yml` at the project root also embeds Elasticsearch + Kibana, so you don't need it for the default workflow.

## Quick Start (Docker — recommended)

```bash
cp .env.example .env             # set ES_PASSWORD, KIBANA_PASSWORD, etc.
make build-dev                   # build the dev image
make up-dev                      # start Elasticsearch + Kibana + REST API + Web App
```

Then open:
- REST API docs: http://localhost:8002/docs
- Web App: http://localhost:5000
- Kibana: http://localhost:5601
- Elasticsearch: http://localhost:9200 (user `elastic`)

Useful commands:

```bash
make help                        # list all targets
make logs                        # tail logs for all services
make shell-api                   # bash inside the rest_api container
make ner-spacy INPUT=./data MODEL=fr_core_news_lg
make index INPUT=./data INDEX=my_index ES_PASSWORD=changeme
make up-dev-proxy                # up-dev-search + OpenSearch (9201, Dashboards 5602) + Solr (8983) for search_proxy
make down                        # stop the stack (OpenSearch + Solr included; NOT the AI stack → make -C llamacpp down)
make stack-reset-elastic         # wipe Elasticsearch + Kibana volumes only (keeps model caches)
make stack-reset-all             # ⚠️ also drops model cache + Elasticsearch data
```

See [`REFERENCE_GUIDE.md`](REFERENCE_GUIDE.md) for the full list of commands and pipeline details.

## Quick Start — blog search prototype

Bilingual EN/FR demo over the Elastic blog corpus, comparing 4 retrieval modes
side-by-side.

Specifications, implementation plan and live status (what is
delivered, what remains, next step) :
[`docs/specs-plan-prototype-blog-search.md`](docs/specs-plan-prototype-blog-search.md).

```bash
cp .env.example .env             # set ES_PASSWORD, KIBANA_PASSWORD, etc.
make build-dev
make up-dev-search               # adds search-api (8001) + search-ui (5001)
make crawl-setup-semantic        # semantic templates + inference endpoints (elser-en/e5-multi)
make crawl-setup-rerank          # rerank-fr / rerank-en → tei-rerank (infer-host:8091)
make index INPUT=<dir-EN> INDEX=crawl-semantic-en-elastic-search-labs   # ingest the EN corpus (embeddings auto via semantic_text)
make index INPUT=<dir-FR> INDEX=crawl-semantic-fr-elastic-search-labs   # ingest the FR corpus
```

Open <http://localhost:5001> for the multi-engine comparison page (needs
`make up-dev-proxy`; `/compare` redirects there); the Elasticsearch-only page
is <http://localhost:5001/elasticsearch>. Both pages share a query history
("+" next to the query field, suggestions on focus) stored in
`data/search-history.txt` (`SEARCH_HISTORY_FILE`), see
[`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md) §4.10.
Functional details: see
[`themes/semantic_search/rest_api/API_DOCUMENTATION.md`](themes/semantic_search/rest_api/API_DOCUMENTATION.md)
and `REFERENCE_GUIDE.md` §2.5.

## Backup / Restore (Elasticsearch)

Two Make targets capture and repopulate everything that must survive a manual
volume wipe (a *new* cluster with a different UUID):

```bash
make stack-backup-elastic        # snapshot crawl-* + export config bundle (non-destructive)
make stack-restore-elastic       # rebuild a fresh cluster in dependency order
```

**Prerequisite** — the snapshot repository lives on a filesystem path shared with
the Elasticsearch container. The `path.repo=/backup` env var and the `es-backup:/backup`
volume must be present in `docker-compose.yml` (already wired; apply with
`make up-dev` after pulling) before either target works. The named volume is
created `root:root` by Docker, but Elasticsearch runs as uid 1000 / gid 0 and
cannot write there until it is made group-writable — once, after the volume is
first created:

```bash
docker exec -u 0 $(docker ps -qf name=elasticsearch) sh -c 'chown 1000:0 /backup && chmod 2775 /backup'
```

Overridable variables (defaults match the repo, TLS off):

| Variable | Default | Meaning |
| --- | --- | --- |
| `ES_URL` | `http://localhost:9200` | Elasticsearch base URL |
| `KBN_URL` | `http://localhost:5601` | Kibana base URL (data-view export/import) |
| `SNAPSHOT_REPO` | `backup` | fs snapshot repository name |
| `REPO_PATH` | `/backup` | `path.repo` location inside the Elasticsearch container |
| `INDICES` | `crawl-*` | index pattern to snapshot |
| `ARTIFACTS_DIR` | `./backup-artifacts` | output bundle (git-ignored) |

**Comprehensive backup, surgical restore.** The backup takes a *complete*
snapshot (`include_global_state:true`, all feature states) and writes an audit
bundle to `ARTIFACTS_DIR/` (`component_templates.json`, `index_templates.json`,
`inference.json`, `pipelines.json`, `dataviews.ndjson`, `manifest.json`). The
restore is deliberately **indices-only** (`include_global_state:false`): it
rebuilds templates, the `rerank-text` pipeline and all 5 inference endpoints from
the authoritative repo JSON via the canonical `crawl-setup-semantic` /
`crawl-setup-rerank` / `crawl-setup-bge-m3` targets, then restores just the
`crawl-*` data. Replaying the snapshot's global state would clobber those
freshly-created endpoints (and re-import the redacted `bge-m3` config), so it is
skipped. Restore order is non-negotiable: trial license → inference endpoints →
deployment-readiness gate → data indices → Kibana data views. The external
`bge-m3` endpoint validates against `tei-embed` (`:8090`) at creation time, so
that service must be up before restoring (`make -C llamacpp llamacpp-up`).

`make stack-restore-elastic` is idempotent — re-running it deletes and restores
the target indices again.

### Cycle complet backup → reset → restore

Enchaînement copier-coller pour repartir d'un cluster vierge (nouvel UUID, trial
renouvelé) sans perdre les données. **Ce qui survit au reset :** le volume
`eslabs-es-backup` (le snapshot, monté sur `/backup`), les caches modèles, et le
répertoire hôte `./backup-artifacts/` (manifest + data views). `stack-reset-elastic`
ne supprime **que** `eslabs-es-data` + `eslabs-kibana-data`. À ne **pas** confondre
avec `stack-reset-all`, qui détruit *tous* les volumes — y compris `es-backup` et le
fix de permissions `/backup` — et rend donc la restauration impossible.

**0. Prérequis (une fois).** Wiring compose appliqué (`path.repo=/backup` +
volume `es-backup:/backup`, déjà dans `docker-compose.yml`) puis `/backup`
accessible en écriture par Elasticsearch, et service d'embedding externe joignable :

```bash
make up-dev
docker exec -u 0 $(docker ps -qf name=elasticsearch) sh -c 'chown 1000:0 /backup && chmod 2775 /backup'
make -C llamacpp llamacpp-up       # tei-embed sur :8090, requis par bge-m3 au restore
```

**1. Backup** (non destructif, stack en marche + Kibana up) :

```bash
make stack-backup-elastic        # → snapshot snap-<ts> + bundle ./backup-artifacts/ ; vérifier state=SUCCESS
```

**2. Reset** (wipe → nouveau cluster, trial 30 j renouvelé) :

```bash
make stack-reset-elastic         # taper "yes" ; supprime UNIQUEMENT es-data + kibana-data, relance Elasticsearch+Kibana
```

**3. Start / prérequis avant restore.** Elasticsearch + Kibana sont déjà relancés par le
reset (qui attend le health 200). S'assurer que l'embedding externe pour `bge-m3`
répond bien 1024 dims sur `:8090` (`crawl-setup-bge-m3` le vérifie et échoue
sinon), et — en option, pour l'UI de recherche — démarrer la pile complète :

```bash
make -C llamacpp llamacpp-up       # si pas déjà lancé à l'étape 0
make up-dev-search               # optionnel : search-api + search-ui
```

**4. Restore** (surgical, indices-only, rejouable) :

```bash
make stack-restore-elastic       # trial → inference → gate routing_state=started → restore crawl-* → data views → checks
```

**5. Vérification** :

```bash
make crawl-diagnosis             # tous les endpoints d'inférence disponibles
```

Puis contrôler `_count > 0` sur un index `crawl-semantic-*`, qu'une requête
sémantique renvoie des hits, et que la data view apparaît dans Kibana.

## Quick Start — llama.cpp (optional: local or remote LLM for RAG)

The RAG mode (`/api/rag`) needs an OpenAI-compatible LLM. A standalone, portable
stack in [`llamacpp/`](llamacpp/README.md) provides one (`llama-server`, one
served GGUF model, no API key) — runnable on this machine (basic GPU) or copied
to a remote GPU host.

```bash
make -C llamacpp llamacpp-up     # start llama.cpp (GPU), serves one model on :8080
```

Then in `.env` point `search_api` at it and recreate it:

```dotenv
# Env default (host = infer-host alias, switched by make infer-local / infer-remote):
LLM_BASE_URL=http://infer-host:8080/v1
LLM_API_KEY=not-needed
LLM_MODEL=gemma-3-4b-it-Q4_K_M   # the model it serves (LLAMACPP_ALIAS)
# Optional — several servers in the UI selector; root URL, NO /v1 (the model is
# auto-discovered via /v1/models). Unset → one "Défaut (env)" server from LLM_BASE_URL.
LLAMACPP_SERVERS="llamacpp=http://infer-host:8080"
```

```bash
docker compose up -d search_api
```

A **"llama.cpp (local)"** server then appears in the RAG *Serveur LLM* dropdown;
pick it and the served model is discovered automatically in *Modèle LLM*.
Remote APIs (OpenAI, Gemini, Anthropic) stay available through their keys.
Full prerequisites (NVIDIA Container Toolkit), CPU fallback and model choices:
[`llamacpp/README.md`](llamacpp/README.md).

## Quick Start (without Docker — advanced)

```bash
# Install dependencies
pip install -r themes/enrichment/rest_api/requirements.txt
pip install -r requirements-batch.txt

# Start the REST API
python themes/enrichment/start_rest_api.py        # http://localhost:8002

# Start the web UI (in another terminal)
python themes/enrichment/start_web_app.py         # http://localhost:5000

# Run a batch script (from the repo root)
python themes/enrichment/ner/scripts/crawler_post_process_ner.py \
    --input ./data --mode spacy --model fr_core_news_lg
```

## Supported models

### NER

| Backend | Models |
|---|---|
| SpaCy | `fr_core_news_sm` / `md` / `lg` |
| Transformers | `Jean-Baptiste/camembert-ner` |
| Flair | `flair/ner-french`, `flair/ner-english`, `flair/ner-english-large`, `flair/ner-english-fast`, `flair/ner-multi`, `flair/ner-multi-fast` |
| Elasticsearch | Any NER model deployed in an Elasticsearch cluster |
| SpaCy-LLM | LLM-backed extraction via a SpaCy config |

The base NER class (`themes/enrichment/ner/modules/nlp_ner/base_nlp_ner.py`) applies a consistent filter:
- Drops entities containing special characters (quotes, punctuation only)
- Requires at least one alphabetic character
- Normalises labels to `ORG`, `PER`, `LOC`
- Performs case-insensitive deduplication

### Keywords

| Backend | Models |
|---|---|
| KeyBERT | `all-MiniLM-L6-v2`, `distilbert-base-nli-mean-tokens`, `all-mpnet-base-v2`, any sentence-transformers model |
| KeyLLM | `gpt-3.5-turbo`, `gpt-4`, `claude-3-sonnet`, any OpenAI-compatible endpoint — automatic KeyBERT fallback |
| TextRank | Driven by a SpaCy model (`*_core_news_*`, `*_core_web_*`) |
| SpaCy | Pure linguistic features (POS tagging) |

## Documentation

- [`docs/specs-plan-prototype-blog-search.md`](docs/specs-plan-prototype-blog-search.md) — Semantic search prototype: specs + implementation plan + live status
- [`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md) — Multi-engine (Elasticsearch / OpenSearch / Solr) vector search & RAG test tool `search_proxy`: study, native capability matrix, usage, POC and comparison results (lots 2 to 4, 6 and 7 done)
- [`docs/search-multi-backend-guide.md`](docs/search-multi-backend-guide.md) — User guide of the `/compare` page: purpose, the two comparison views, search types, rerank options, pagination, preselection, RAG, defaults
- [`docs/search-multi-backend-schemas.md`](docs/search-multi-backend-schemas.md) — Mermaid diagrams of `search_proxy`, one per engine: indexing, search, reranking and RAG phases, with services, models and flows (shown as PNG rendered by `make docs-schemas`; the Mermaid source in the document is authoritative)
- [`docs/etude-comparative-ecarts-moteurs.md`](docs/etude-comparative-ecarts-moteurs.md) — Behaviour gaps between Elasticsearch, OpenSearch and Solr found by `search_proxy`: causes, workarounds tried, impossibilities (base for the final synthesis / blog post)
- [`docs/etude-comparative-journal.md`](docs/etude-comparative-journal.md) — Dated chronology of the comparative study: one line + link per engine gap (detailed in the gaps doc above), full entries for infra / tooling problems and their fix
- [`docs/archives/`](docs/archives/README.md) — Archived documents (no longer describing the project), each with the reason and its replacement
- [`REFERENCE_GUIDE.md`](REFERENCE_GUIDE.md) — Docker commands + functional description of pipelines
- [`themes/enrichment/rest_api/API_DOCUMENTATION.md`](themes/enrichment/rest_api/API_DOCUMENTATION.md) — REST endpoint reference
- [`themes/enrichment/rest_api/POSTMAN_SETUP.md`](themes/enrichment/rest_api/POSTMAN_SETUP.md) — Postman collection setup
- External articles linked at the top of this README

## Data directories

- `data/` — Raw and processed JSON files (gitignored)
- `data/output/` — Crawler output
- `local-cached/` — SpaCy cached files
- `themes/enrichment/ner/tests/` — NER comparison test results

## General instructions

- Ignore `.backup/`, `.secrets/`, `.vscode/`, `.idea/` directories
- Ignore `data/`, `local-cached/`, `docs/illustrations/` (except the versioned diagrams `search-multi-backend-schemas-*.png`, rendered by `make docs-schemas`)
- Batch scripts live under `themes/<family>/<sub>/scripts/` (NER, Keywords) and `shared/` (generic post-processing + indexer)

## Online references

- [Keyword Extraction Methods in NLP](https://www.geeksforgeeks.org/nlp/keyword-extraction-methods-in-nlp/)
- [KeyBERT documentation](https://maartengr.github.io/KeyBERT/guides/quickstart.html)
- [KeyLLM documentation](https://maartengr.github.io/KeyBERT/guides/keyllm.html)
