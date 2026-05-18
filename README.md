# ElasticStack NLP Lab

> Laboratory combining Elasticsearch and NLP: web crawling, Named Entity Recognition (NER), keywords extraction, and indexing into Elasticsearch.

Author: Dominique Béjean — dominique.bejean@eolya.fr

Related articles:
- [Elastic Open Web Crawler](https://www.eolya.fr/elastic-open-web-crawler/)
- [Extraction d'entités nommées pour une indexation dans Elasticsearch ou Solr](https://www.eolya.fr/extraction-dentites-nommees-pour-une-indexation-dans-elasticsearch-ou-solr/)

---

## Components

- **REST API** (`rest_api/`, FastAPI, port 8000) — programmatic NER / keyword endpoints
- **Sample Web App** (`sample_web_app/`, Flask, port 5000) — interactive demo UI
- **NLP modules** (`modules/nlp_ner/`, `modules/nlp_keywords/`) — factory-based shared library
- **Batch scripts** (`scripts/`) — crawling post-processing, indexer, quality tests
- **Elasticsearch + Kibana** — included in the main `docker-compose.yml`

## Project structure

```
ElasticStack_ia/labs/
├── modules/                       # Shared NLP processing modules
│   ├── nlp_ner/                   # NER: SpaCy, Transformers, Flair, SpaCy-LLM, Elasticsearch
│   │   ├── base_nlp_ner.py
│   │   ├── factory.py
│   │   ├── spacy.py
│   │   ├── transformers.py
│   │   ├── flair.py
│   │   ├── spacy_llm.py
│   │   └── elasticsearch.py
│   └── nlp_keywords/              # Keywords: KeyBERT, KeyLLM, TextRank, SpaCy
│       ├── base_nlp_keywords.py
│       ├── factory.py
│       ├── keybert.py
│       ├── keyllm.py
│       ├── textrank.py
│       └── spacy.py
│
├── rest_api/                      # FastAPI REST API
│   ├── rest_api.py
│   ├── models.py
│   ├── requirements.txt
│   ├── API_DOCUMENTATION.md
│   └── POSTMAN_SETUP.md
│
├── sample_web_app/                # Flask demo UI
│   ├── app.py
│   └── templates/index.html
│
├── scripts/                       # Batch processing scripts
│   ├── crawler_post_process_ner.py
│   ├── crawler_post_process_keywords.py
│   ├── elasticsearch_indexer.py
│   ├── ner_extraction_quality.py
│   ├── test_keybert_keyllm.py
│   ├── requirements.txt
│   └── helpers/
│
├── crawler/                       # Elastic Open Crawler config + launcher
├── elastic-start-local/           # Standalone ES/Kibana stack (kept for reference)
├── data/                          # Input / processed data (gitignored)
├── tests/                         # Test results (gitignored)
│
├── config.py                      # Centralized Python path configuration
├── start_rest_api.py              # REST API startup script
├── start_web_app.py               # Web app startup script
│
├── Dockerfile                     # Multi-stage image (base → deps → dev / prod)
├── docker-compose.yml             # Base services (ES, Kibana, rest_api, web_app, runner)
├── docker-compose.dev.yml         # Dev overrides (hot-reload, code mounted)
├── docker-compose.prod.yml        # Prod overrides (workers, healthchecks)
├── Makefile                       # Stack lifecycle + scripted batch commands
├── .env.example                   # Template for required environment variables
└── REFERENCE_GUIDE.md             # Detailed Docker + pipelines usage guide
```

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
make clean                       # ⚠️ also drops model cache + ES data
```

See [`REFERENCE_GUIDE.md`](REFERENCE_GUIDE.md) for the full list of commands and pipeline details.

## Quick Start (without Docker — advanced)

```bash
# Install dependencies
pip install -r rest_api/requirements.txt
pip install -r scripts/requirements.txt

# Start the REST API
python start_rest_api.py        # http://localhost:8000

# Start the web UI (in another terminal)
python start_web_app.py          # http://localhost:5000

# Run a batch script
cd scripts/
python crawler_post_process_ner.py --input ../data --mode spacy --model fr_core_news_lg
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

The base NER class (`modules/nlp_ner/base_nlp_ner.py`) applies a consistent filter:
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

- [`REFERENCE_GUIDE.md`](REFERENCE_GUIDE.md) — Docker commands + functional description of pipelines
- [`rest_api/API_DOCUMENTATION.md`](rest_api/API_DOCUMENTATION.md) — REST endpoint reference
- [`rest_api/POSTMAN_SETUP.md`](rest_api/POSTMAN_SETUP.md) — Postman collection setup
- External articles linked at the top of this README

## Data directories

- `data/` — Raw and processed JSON files (gitignored)
- `data/output/` — Crawler output
- `local-cached/` — SpaCy cached files
- `tests/ner/` — NER comparison test results

## General instructions

- Ignore `.backup/`, `.secrets/`, `.vscode/`, `.idea/` directories
- Ignore `data/`, `tests/`, `local-cached/`, `docs/illustrations/`
- Batch scripts live in `scripts/`

## Online references

- [Keyword Extraction Methods in NLP](https://www.geeksforgeeks.org/nlp/keyword-extraction-methods-in-nlp/)
- [KeyBERT documentation](https://maartengr.github.io/KeyBERT/guides/quickstart.html)
- [KeyLLM documentation](https://maartengr.github.io/KeyBERT/guides/keyllm.html)
