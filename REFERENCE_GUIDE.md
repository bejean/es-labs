# Reference Guide

Detailed reference for running the ElasticStack NLP Lab on Docker and triggering its pipelines.

## 1. Docker stack lifecycle

All commands assume you have copied `.env.example` to `.env` and set at least `ES_PASSWORD` and `KIBANA_PASSWORD`.

### 1.1 Make targets

`make help` lists every available target. The most common ones:

| Target | Action |
|---|---|
| `make build-dev` | Build the dev image (base → deps → dev) |
| `make build-prod` | Build the prod image (base → deps → prod, code baked in) |
| `make up-dev` | Start ES, Kibana, REST API and Web App in dev mode |
| `make up-prod` | Same in prod mode (workers + healthchecks) |
| `make down` | Stop and remove containers (volumes preserved) |
| `make logs` | Follow logs for all services |
| `make ps` | Show service status |
| `make shell-api` | Open a bash session inside `rest_api` |
| `make shell-web` | Open a bash session inside `web_app` |
| `make stack-reset-elastic` | Wipe ES + Kibana volumes only, restart them (preserves model caches; renews the 30-day trial license) |
| `make stack-reset-all` | Stop containers **and delete volumes** (loses model cache + ES data) |

### 1.2 Dev vs. prod

| Aspect | Dev | Prod |
|---|---|---|
| Build target | `dev` | `prod` |
| Code source | Bind-mounted (`./:/app`), live edits | Copied into the image (`COPY . /app`) |
| REST API server | `python themes/enrichment/start_rest_api.py` (uvicorn embedded) | `python themes/enrichment/start_rest_api.py` |
| Web app server | `python themes/enrichment/start_web_app.py` (Flask debug) | `python themes/enrichment/start_web_app.py` (Flask) |
| Healthchecks | Disabled | Enabled on ES, Kibana, API, Web |
| Restart policy | No | `unless-stopped` |

> The prod compose currently runs the same Flask/uvicorn entry-points as dev (no gunicorn / `--reload` flag). Switching the prod web app to gunicorn is a Makefile/compose change tracked separately.

### 1.3 Health verification

```bash
curl http://localhost:8000/api/health
curl http://localhost:5000/
curl -u elastic:$ES_PASSWORD http://localhost:9200
curl http://localhost:5601
```

### 1.4 Persistent volumes

| Volume | Purpose |
|---|---|
| `es-data` | Elasticsearch indices |
| `kibana-data` | Kibana settings |
| `hf-cache` | HuggingFace models (Transformers, KeyBERT, sentence-transformers) |
| `flair-cache` | Flair models |
| `spacy-cache` | SpaCy data |

First run is slow because models are downloaded into these volumes. Subsequent runs are instant. Use `make stack-reset-all` to wipe them.

### 1.5 Index templates + ingest pipeline NER

Crawler index templates and the NER ingest pipeline live under [`elasticsearch/`](elasticsearch/README.md), split into composable component templates and three index templates that match these patterns:

| Pattern              | Template name      | Mapping                                  |
| -------------------- | ------------------ | ---------------------------------------- |
| `crawler-*`          | `crawler-minimal`  | base fields                              |
| `crawler_ner-*`      | `crawler-ner`      | base + `tags.{MISC,ORG,PER,LOC}`         |
| `crawler_semantic-*` | `crawler-semantic` | base + `title.semantic` (`semantic_text`)|

Install order and curl commands are documented in [`elasticsearch/README.md`](elasticsearch/README.md).
Use `make crawler-setup` to (re)install all crawler component + index templates and the `crawler-ner` ingest pipeline; `make crawler-status` simulates each index pattern and lists what is installed.

---

## 2. Pipelines — functional description

### 2.1 NER (Named Entity Recognition)

Backends, all built through `themes/enrichment/ner/modules/nlp_ner/factory.py`:

- **SpaCy** — `fr_core_news_sm` / `md` / `lg`
- **Transformers** — e.g. `Jean-Baptiste/camembert-ner`
- **Flair** — `flair/ner-french`, `flair/ner-english`, etc.
- **SpaCy-LLM** — driven by a `.cfg` config file
- **Elasticsearch** — for models deployed in an ES cluster

Common filtering rules applied by `themes/enrichment/ner/modules/nlp_ner/base_nlp_ner.py`:
- Drop entities with only special characters
- Require at least one alphabetic character
- Standardise labels to `ORG`, `PER`, `LOC`
- Case-insensitive deduplication

Docker commands:

```bash
make ner-spacy INPUT=./data MODEL=fr_core_news_lg
make ner-transformers INPUT=./data MODEL=Jean-Baptiste/camembert-ner
make ner-flair INPUT=./data MODEL=flair/ner-french
make ner-quality INPUT=./data
```

Override `INPUT` / `MODEL` on the command line. Outputs are written next to the input directory (mounted in the runner container at `/app/data`).

### 2.2 Keywords extraction

Backends, all built through `themes/enrichment/keywords/modules/nlp_keywords/factory.py`:

- **KeyBERT** — transformer embeddings (default `all-MiniLM-L6-v2`)
- **KeyLLM** — LLM-driven extraction with **automatic KeyBERT fallback** when the LLM is unavailable
- **TextRank** — graph-based ranking on top of a SpaCy parse
- **SpaCy** — pure POS-based extraction

Docker commands:

```bash
make keywords-keybert INPUT=./data MODEL=distilbert-base-nli-mean-tokens
make keywords-textrank INPUT=./data MODEL=fr_core_news_sm
```

### 2.3 Elasticsearch indexer

`shared/indexer/elasticsearch_indexer.py` ingests processed JSON files into an index. Index name, ingest pipeline, host and credentials are all configurable.

```bash
make index INPUT=./data INDEX=my_index ES_PASSWORD=$$(grep ES_PASSWORD .env | cut -d= -f2)
```

Inside the Docker network, the indexer talks to `http://elasticsearch:9200`. Override with `ES_HOST=...` if needed.

### 2.4 Crawling

The Elastic Open Crawler is launched by `crawler/crawl.sh`. The script itself runs `docker run`, so the `make crawl` target executes it on the host (no docker-in-docker):

```bash
make crawl CONFIG=crawler/config/example.yml OUTPUT=./data/output
```

### 2.5 Semantic / hybrid search prototype (blog Elastic)

The `themes/semantic_search/` family implements a bilingual EN/FR search demo
over the `elastic-search-labs-blog-{en,fr}` corpus. Four retrieval modes are
exposed by the same `POST /api/search` endpoint:

| Mode          | Stage 1                                           | Stage 2 (re-ranking)                                    |
| ------------- | ------------------------------------------------- | -------------------------------------------------------- |
| `bm25`        | BM25 over `title^3, meta_description^2, body`     | —                                                        |
| `bm25_rerank` | BM25                                              | `rerank-en` (.rerank-v1) or `rerank-fr` (bge-reranker-v2-m3) |
| `semantic`    | `semantic_text` on `body_semantic` (ELSER / E5)   | —                                                        |
| `hybrid`      | BM25 + semantic combined by RRF                   | —                                                        |

At **query** time, language is auto-detected by `lang_ident_model_1` (or forced
to `en`/`fr`) to pick the target index. At **index** time there is no language
detection: each source directory is already single-language and indexed directly
into `blog-en` or `blog-fr`.

**Ports**

- search-api (FastAPI): http://localhost:8001 — `/api/search`, `/api/health`, `/docs`
- search-ui  (Flask) : http://localhost:5001 — side-by-side comparison page

**End-to-end commands**

```bash
make up-dev-search          # ES + Kibana + enrichment API/UI + search-api/search-ui
make blog-setup             # templates + inference endpoints + FR reranker via Eland
make index INPUT=<dir-EN> INDEX=blog-en   # ingest EN corpus (embeddings auto via semantic_text)
make index INPUT=<dir-FR> INDEX=blog-fr   # ingest FR corpus
make blog-status            # green
open http://localhost:5001
```

**API**

```bash
curl -sS -X POST http://localhost:8001/api/search \
     -H 'Content-Type: application/json' \
     -d '{"query":"vector quantization","mode":"hybrid","lang":"auto","size":5}'
```

Full endpoint reference: [`themes/semantic_search/rest_api/API_DOCUMENTATION.md`](themes/semantic_search/rest_api/API_DOCUMENTATION.md).

---

## 3. APIs and web interface

### 3.1 REST API (FastAPI)

- URL: http://localhost:8000
- Interactive docs: http://localhost:8000/docs
- Default credentials: `admin` / `admin123`

Quick smoke test:

```bash
curl http://localhost:8000/api/health
curl -X POST http://localhost:8000/api/auth/token \
     -H "Content-Type: application/json" \
     -d '{"username": "admin", "password": "admin123"}'
```

Full endpoint reference: [`themes/enrichment/rest_api/API_DOCUMENTATION.md`](themes/enrichment/rest_api/API_DOCUMENTATION.md).

NER and Keywords endpoints are grouped in the Swagger UI under the tags `enrichment:ner` and `enrichment:keywords`.

### 3.2 Sample Web App (Flask)

- URL: http://localhost:5000
- Pick a NER or Keywords backend, then a model, then submit text
- Models are lazy-loaded and cached in memory inside the container

---

## 4. Tests and quality

```bash
make test-keywords                          # themes/enrichment/keywords/scripts/test_keybert_keyllm.py
```

NER quality comparison lives under `themes/enrichment/ner/scripts/ner_extraction_quality.py`, with fixtures and reference output in `themes/enrichment/ner/tests/`. Run it through the Makefile:

```bash
make ner-quality INPUT=./data
```

---

## 5. Troubleshooting

**First launch is slow.** Models (HF, Flair, SpaCy) are downloaded into the cache volumes on first use. Subsequent calls are instant.

**Container OOM-killed when loading large models.** Increase the memory allocated to Docker (8 GB or more recommended for `*_lg` SpaCy / large Transformers).

**Elasticsearch refuses connections.** Check that `ES_PASSWORD` in `.env` matches what's in the container env, and that the ES healthcheck passes (`make ps`). Wait ~30 s on first launch.

**`make crawl` fails with "cannot connect to Docker daemon".** The crawler shell script calls `docker run` directly; make sure your user can talk to the Docker daemon on the host.

**Hot-reload not picking up changes.** Check that the dev compose file is in use (`make ps` should show `labs-rest-api`); the bind mount `./:/app` makes the project source available inside the container.
