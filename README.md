# ElasticStack NLP Lab

> Laboratory combining Elasticsearch and NLP: web crawling, Named Entity Recognition (NER), keywords extraction, and indexing into Elasticsearch.

Author: Dominique Béjean — dominique.bejean@eolya.fr

Related articles:
- [Elastic Open Web Crawler](https://www.eolya.fr/elastic-open-web-crawler/)
- [Extraction d'entités nommées pour une indexation dans Elasticsearch ou Solr](https://www.eolya.fr/extraction-dentites-nommees-pour-une-indexation-dans-elasticsearch-ou-solr/)

---

## Components

- **REST API** (`themes/enrichment/rest_api/`, FastAPI, port 8000) — NER + Keywords endpoints, grouped under the Swagger tags `enrichment:ner` and `enrichment:keywords`
- **Sample Web App** (`themes/enrichment/sample_web_app/`, Flask, port 5000) — interactive demo UI with NER and Keywords tabs
- **NLP modules per sub-theme** (`themes/enrichment/{ner,keywords}/modules/`) — factory-based libraries (SpaCy, Transformers, Flair, KeyBERT, KeyLLM, …)
- **Batch scripts per sub-theme** (`themes/enrichment/{ner,keywords}/scripts/`) plus generic scripts under `shared/` (post-processing, Elasticsearch indexer)
- **Semantic Search prototype** (`themes/semantic_search/`) — bilingual EN/FR blog search demo with 4 retrieval modes (`bm25`, `bm25_rerank`, `semantic`, `hybrid`). Search API on port 8001, comparison UI on port 5001.
- **Elasticsearch + Kibana** — included in the main `docker-compose.yml`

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
│   └── semantic_search/                 # Family: bilingual blog search prototype (4 modes)
│       ├── modules/nlp_semantic_search/ # bm25 / bm25_rerank / semantic / hybrid retrievers
│       ├── rest_api/                    # FastAPI app (port 8001) + search_router + models
│       │   ├── rest_api.py
│       │   ├── search_router.py
│       │   ├── models.py
│       │   ├── requirements.txt
│       │   └── API_DOCUMENTATION.md
│       ├── sample_web_app/app.py        # Flask shell that registers search_bp
│       ├── web/search_bp.py             # Blueprint + comparison page + /api/search-proxy
│       ├── web/templates/index.html     # Side-by-side comparison UI (port 5001)
│       └── scripts/normalize_blog_input.py  # Quick sanity check of crawler output
│
├── shared/                              # Generic infrastructure shared across families
│   ├── post_process/crawler_post_process.py   # Generic crawler post-processing
│   ├── indexer/elasticsearch_indexer.py       # Generic ES bulk indexer
│   └── helpers/                               # Common helpers
│
├── crawler/                             # Elastic Open Crawler config + launcher
├── elasticsearch/                       # Composable ES templates + ingest pipelines + inference
│   ├── components/                      # Reusable component templates (crawler-settings, crawler-mappings-{en,fr,ner,semantic-en,semantic-fr})
│   ├── index-templates/                 # crawl-{en,fr}[-ner|-semantic]-template (6 patterns crawl-…-*)
│   ├── inference-endpoints/             # elser-en, e5-multi, rerank-en, rerank-fr, lang-ident
│   ├── pipelines/                       # crawler-ner.json, rerank-text.json
│   ├── scripts/setup-{minimal,ner,semantic}-stack.sh  # Per-feature bootstrap (+ shared lib.sh)
│   └── README.md                        # Install order + curl commands
├── elastic-start-local/                 # Standalone ES/Kibana stack (kept for reference)
├── data/                                # Input / processed data (gitignored)
├── docs/                                # Architecture references and illustrations
│
├── config.py                            # Centralized Python path wiring for themed modules
├── requirements-batch.txt               # Dependencies for batch scripts (NER + Keywords)
│
├── Dockerfile                           # Multi-stage image (base → deps → dev / prod)
├── docker-compose.yml                   # Base services (ES, Kibana, rest_api, web_app, runner)
├── docker-compose.dev.yml               # Dev overrides (hot-reload, code mounted)
├── docker-compose.prod.yml              # Prod overrides (healthchecks, restart policy)
├── Makefile                             # Stack lifecycle + scripted batch commands
├── .env.example                         # Template for required environment variables
└── REFERENCE_GUIDE.md                   # Detailed Docker + pipelines usage guide
```

> **Architecture by thematic family.** Each family (`enrichment` today, `semantic_search` tomorrow) is self-contained under `themes/<family>/`. Adding a new family is mostly a matter of copying a sub-folder layout; only `shared/` and the root infrastructure (compose, Makefile, `config.py`) are cross-cutting.

> **Note** — `elastic-start-local/` is kept as-is for standalone usage. The main `docker-compose.yml` at the project root also embeds Elasticsearch + Kibana, so you don't need it for the default workflow.

## Quick Start (Docker — recommended)

```bash
cp .env.example .env             # set ES_PASSWORD, KIBANA_PASSWORD, etc.
make build-dev                   # build the dev image
make up-dev                      # start ES + Kibana + REST API + Web App
```

Then open:
- REST API docs: http://localhost:8000/docs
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
make down                        # stop the stack
make stack-reset-elastic         # wipe ES + Kibana volumes only (keeps model caches)
make stack-reset-all             # ⚠️ also drops model cache + ES data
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
make crawl-setup-semantic        # semantic templates + inference endpoints (elser-en/e5-multi/rerank-en)
make crawl-setup-rerank-fr       # optional: FR reranker (Eland)
make index INPUT=<dir-EN> INDEX=crawl-semantic-en-elastic-search-labs   # ingest the EN corpus (embeddings auto via semantic_text)
make index INPUT=<dir-FR> INDEX=crawl-semantic-fr-elastic-search-labs   # ingest the FR corpus
```

Open <http://localhost:5001>. Functional details: see
[`themes/semantic_search/rest_api/API_DOCUMENTATION.md`](themes/semantic_search/rest_api/API_DOCUMENTATION.md)
and `REFERENCE_GUIDE.md` §2.5.

## Quick Start — Ollama (optional: local or remote LLM for RAG)

The RAG mode (`/api/rag`) needs an OpenAI-compatible LLM. A standalone, portable
stack in [`ollama/`](ollama/README.md) provides one — runnable on this machine
(basic GPU) or copied to a remote GPU host.

```bash
make -C ollama up                # start Ollama (GPU) + auto-pull llama3.2:3b
```

Then in `.env` point `search_api` at it and recreate it:

```dotenv
LLM_BASE_URL=http://host.docker.internal:11434/v1   # remote host → http://<gpu-host-ip>:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=llama3.2:3b            # must be one of OLLAMA_MODELS
```

```bash
docker compose up -d search_api
```

Full prerequisites (NVIDIA Container Toolkit), CPU fallback and model choices:
[`ollama/README.md`](ollama/README.md).

### RAG avec vLLM

The same stack also ships a vLLM backend (OpenAI-native, one served model, no
API key). Start its profile and point the UI server selector at it:

```bash
make -C ollama vllm-up           # start vLLM (GPU), serves one model on :8000
```

```dotenv
# In .env — root URL, NO /v1 (the model is auto-discovered via /v1/models):
VLLM_SERVERS="vllm=http://host.docker.internal:8000"
```

```bash
docker compose up -d search_api
```

A **"vLLM (local)"** server then appears in the RAG *Serveur LLM* dropdown; pick
it and the served model is discovered automatically in *Modèle LLM*.

### RAG avec llama.cpp

The stack also ships a **llama.cpp** backend (`llama-server`, OpenAI-native, one
served GGUF model, no API key) — a lightweight alternative to vLLM. Start its
profile and point the UI server selector at it:

```bash
make -C ollama llamacpp-up       # start llama.cpp (GPU), serves one model on :8080
```

```dotenv
# In .env — root URL, NO /v1 (the model is auto-discovered via /v1/models):
LLAMACPP_SERVERS="llamacpp=http://host.docker.internal:8080"
```

```bash
docker compose up -d search_api
```

A **"llama.cpp (local)"** server then appears in the RAG *Serveur LLM* dropdown;
pick it and the served model is discovered automatically in *Modèle LLM*.

## Quick Start (without Docker — advanced)

```bash
# Install dependencies
pip install -r themes/enrichment/rest_api/requirements.txt
pip install -r requirements-batch.txt

# Start the REST API
python themes/enrichment/start_rest_api.py        # http://localhost:8000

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
| Elasticsearch | Any NER model deployed in an ES cluster |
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
- Ignore `data/`, `local-cached/`, `docs/illustrations/`
- Batch scripts live under `themes/<family>/<sub>/scripts/` (NER, Keywords) and `shared/` (generic post-processing + indexer)

## Online references

- [Keyword Extraction Methods in NLP](https://www.geeksforgeeks.org/nlp/keyword-extraction-methods-in-nlp/)
- [KeyBERT documentation](https://maartengr.github.io/KeyBERT/guides/quickstart.html)
- [KeyLLM documentation](https://maartengr.github.io/KeyBERT/guides/keyllm.html)
