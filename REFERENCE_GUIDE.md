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
| `make up-dev` | Start Elasticsearch, Kibana, REST API and Web App in dev mode |
| `make up-prod` | Same in prod mode (workers + healthchecks) |
| `make up-dev-proxy` | `up-dev-search` + OpenSearch (9201) + Solr (8983) for `search_proxy` |
| `make up-prod-proxy` | Same in prod mode |
| `make down` | Stop and remove containers, OpenSearch and Solr included (volumes preserved) |
| `make logs` | Follow logs for all services |
| `make ps` | Show service status |
| `make shell-api` | Open a bash session inside `rest_api` |
| `make shell-web` | Open a bash session inside `web_app` |
| `make stack-reset-elastic` | Wipe Elasticsearch + Kibana volumes only, restart them (preserves model caches; renews the 30-day trial license) |
| `make stack-reset-all` | Stop containers **and delete volumes** (loses model cache + Elasticsearch data) |

### 1.2 Dev vs. prod

| Aspect | Dev | Prod |
|---|---|---|
| Build target | `dev` | `prod` |
| Code source | Bind-mounted (`./:/app`), live edits | Copied into the image (`COPY . /app`) |
| REST API server | `python themes/enrichment/start_rest_api.py` (uvicorn embedded) | `python themes/enrichment/start_rest_api.py` |
| Web app server | `python themes/enrichment/start_web_app.py` (Flask debug) | `python themes/enrichment/start_web_app.py` (Flask) |
| Healthchecks | Disabled | Enabled on Elasticsearch, Kibana, API, Web |
| Restart policy | No | `unless-stopped` |

> The prod compose currently runs the same Flask/uvicorn entry-points as dev (no gunicorn / `--reload` flag). Switching the prod web app to gunicorn is a Makefile/compose change tracked separately.

### 1.3 Health verification

```bash
curl http://localhost:8002/api/health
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

### 1.5 Crawler index templates + ingest pipelines

Crawler index templates, ingest pipelines and inference endpoints live under
[`elasticsearch/`](elasticsearch/README.md), organised as **source (crawl) →
feature → index target** per language. A single base data model is shared by
every feature; the `en`/`fr` variants differ only by their analyzer (and the
embedding endpoint for semantic). The 6 patterns are mutually exclusive:

| Pattern               | Feature   | Mapping                                             | default_pipeline |
| --------------------- | --------- | --------------------------------------------------- | ---------------- |
| `crawl-en-*`          | minimal   | base (english)                                      | —                |
| `crawl-fr-*`          | minimal   | base (french)                                       | —                |
| `crawl-ner-en-*`      | +ner      | base + `tags.{MISC,ORG,PER,LOC}`                    | `crawler-ner`    |
| `crawl-ner-fr-*`      | +ner      | base + `tags.{MISC,ORG,PER,LOC}`                    | `crawler-ner`    |
| `crawl-semantic-en-*` | +semantic | base + `body_semantic` (ELSER) + `rerank_text`      | `rerank-text`    |
| `crawl-semantic-fr-*` | +semantic | base + `body_semantic` (E5) + `rerank_text`         | `rerank-text`    |

Install order and curl commands are documented in [`elasticsearch/README.md`](elasticsearch/README.md).
Use `make crawl-setup-minimal` / `crawl-setup-ner` / `crawl-setup-semantic` to
(re)install each feature stack (idempotent; each re-installs the base
components); `make crawl-status` simulates the 6 patterns and lists the
installed `crawl-*` templates.

---

## 2. Pipelines — functional description

### 2.1 NER (Named Entity Recognition)

Backends, all built through `themes/enrichment/ner/modules/nlp_ner/factory.py`:

- **SpaCy** — `fr_core_news_sm` / `md` / `lg`
- **Transformers** — e.g. `Jean-Baptiste/camembert-ner`
- **Flair** — `flair/ner-french`, `flair/ner-english`, etc.
- **SpaCy-LLM** — driven by a `.cfg` config file
- **Elasticsearch** — for models deployed in an Elasticsearch cluster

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

The crawler image is `eslabs/crawler:1.1-fix579`, built locally from the fork
`bejean/crawler` (branch `lab/1.1-fix579`: upstream 1.1 + the fix of
[elastic/crawler#579](https://github.com/elastic/crawler/issues/579), pages lost
on filenames of 251–255 characters). Build it once before crawling; override
with `CRAWLER_IMAGE=...` (e.g. the official image once a 1.1.x includes the fix).
The build uses the crawler's public `Dockerfile` and requires BuildKit (`docker buildx`).
Context and status: [`docs/journal-etude-comparative.md`](docs/journal-etude-comparative.md#2026-11-30--crawler--pages-perdues-sur-nom-de-fichier-trop-long).

```bash
make crawler-image                       # CRAWLER_SRC=../../ElasticStack/crawler by default
```

### 2.5 Semantic / hybrid search prototype (blog Elastic)

The `themes/semantic_search/` family implements a bilingual EN/FR search demo
over the `crawl-semantic-{en,fr}-elastic-search-labs` corpus. Four retrieval
modes are exposed by the same `POST /api/search` endpoint:

| Mode          | Stage 1                                           | Stage 2 (re-ranking)                                    |
| ------------- | ------------------------------------------------- | -------------------------------------------------------- |
| `bm25`        | BM25 over `title^3, meta_description^2, body`     | —                                                        |
| `bm25_rerank` | BM25                                              | `rerank-en` / `rerank-fr` (bge-reranker-v2-m3 via tei-rerank) |
| `semantic`    | `semantic_text` on `body_semantic` (ELSER / E5)   | —                                                        |
| `hybrid`      | BM25 + semantic combined by RRF                   | —                                                        |

At **query** time, language is auto-detected by `lang_ident_model_1` (or forced
to `en`/`fr`) to pick the target index. At **index** time there is no language
detection: each source directory is already single-language and indexed directly
into a `crawl-semantic-en-*` or `crawl-semantic-fr-*` index.

**Ports**

- search-api (FastAPI): http://localhost:8001 — `/api/search`, `/api/health`, `/docs`
- search-ui  (Flask) : http://localhost:5001 — multi-engine comparison page (`/`) ; Elasticsearch-only page (5 modes) at `/elasticsearch`

**End-to-end commands**

```bash
make up-dev-search          # ES + Kibana + enrichment API/UI + search-api/search-ui
make crawl-setup-semantic   # semantic templates + inference endpoints (elser-en/e5-multi)
make crawl-setup-rerank     # rerank-fr / rerank-en → tei-rerank (infer-host:8091)
make index INPUT=<dir-EN> INDEX=crawl-semantic-en-elastic-search-labs   # ingest EN (embeddings auto via semantic_text)
make index INPUT=<dir-FR> INDEX=crawl-semantic-fr-elastic-search-labs   # ingest FR
make crawl-status           # simulate patterns + list templates
open http://localhost:5001/elasticsearch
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

- URL: http://localhost:8002
- Interactive docs: http://localhost:8002/docs
- Default credentials: `admin` / `admin123`

Quick smoke test:

```bash
curl http://localhost:8002/api/health
curl -X POST http://localhost:8002/api/auth/token \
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

**Elasticsearch refuses connections.** Check that `ES_PASSWORD` in `.env` matches what's in the container env, and that the Elasticsearch healthcheck passes (`make ps`). Wait ~30 s on first launch.

**`make crawl` fails with "cannot connect to Docker daemon".** The crawler shell script calls `docker run` directly; make sure your user can talk to the Docker daemon on the host.

**Hot-reload not picking up changes.** Check that the dev compose file is in use (`make ps` should show `labs-rest-api`); the bind mount `./:/app` makes the project source available inside the container.
