COMPOSE_DEV  = docker compose -f docker-compose.yml -f docker-compose.dev.yml
COMPOSE_PROD = docker compose -f docker-compose.yml -f docker-compose.prod.yml

# Default values for batch targets (override on the command line)
INPUT      ?= ./data
MODEL      ?= fr_core_news_lg
INDEX      ?= labs_default
ES_HOST    ?= http://elasticsearch:9200
ES_PASSWORD ?= elastic

.PHONY: help build-dev build-prod up-dev up-prod down logs ps shell-api shell-web \
        ner-spacy ner-transformers ner-flair ner-quality \
        keywords-keybert keywords-textrank test-keywords \
        semantic-index-embeddings semantic-rerank-eval \
        index crawl crawl-post-process clean

help:              ## List available targets
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*##' '{printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}'

# --- Build ---
build-dev:         ## Build the dev image (deps + dev stage)
	$(COMPOSE_DEV) build

build-prod:        ## Build the prod image (deps + prod stage, code baked in)
	$(COMPOSE_PROD) build

# --- Lifecycle (dev) ---
up-dev:            ## Start the dev stack (ES + Kibana + API + Web, hot-reload)
	$(COMPOSE_DEV) up -d elasticsearch kibana rest_api web_app

up-prod:           ## Start the prod stack (workers, healthchecks, no hot-reload)
	$(COMPOSE_PROD) up -d elasticsearch kibana rest_api web_app

down:              ## Stop and remove containers
	$(COMPOSE_DEV) down

logs:              ## Follow logs for all services
	$(COMPOSE_DEV) logs -f

ps:                ## List running services
	$(COMPOSE_DEV) ps

# --- Interactive shells (dev) ---
shell-api:         ## Open a bash shell inside the rest_api container
	$(COMPOSE_DEV) exec rest_api bash

shell-web:         ## Open a bash shell inside the web_app container
	$(COMPOSE_DEV) exec web_app bash

# === Enrichment / NER ===========================================================
ner-spacy:         ## NER SpaCy: make ner-spacy INPUT=./data MODEL=fr_core_news_lg
	$(COMPOSE_DEV) run --rm runner \
	    python themes/enrichment/ner/scripts/crawler_post_process_ner.py \
	    --input $(INPUT) --mode spacy --model $(MODEL)

ner-transformers:  ## NER Transformers: make ner-transformers INPUT=./data MODEL=Jean-Baptiste/camembert-ner
	$(COMPOSE_DEV) run --rm runner \
	    python themes/enrichment/ner/scripts/crawler_post_process_ner.py \
	    --input $(INPUT) --mode transformers --model $(MODEL) --score_threshold 0.8

ner-flair:         ## NER Flair: make ner-flair INPUT=./data MODEL=flair/ner-french
	$(COMPOSE_DEV) run --rm runner \
	    python themes/enrichment/ner/scripts/crawler_post_process_ner.py \
	    --input $(INPUT) --mode flair --model $(MODEL)

ner-quality:       ## NER extraction quality eval: make ner-quality INPUT=./data
	$(COMPOSE_DEV) run --rm runner \
	    python themes/enrichment/ner/scripts/ner_extraction_quality.py \
	    --input $(INPUT)

# === Enrichment / Keywords ======================================================
keywords-keybert:  ## Keywords KeyBERT: make keywords-keybert INPUT=./data MODEL=distilbert-base-nli-mean-tokens
	$(COMPOSE_DEV) run --rm runner \
	    python themes/enrichment/keywords/scripts/crawler_post_process_keywords.py \
	    --input $(INPUT) --mode keybert --model $(MODEL)

keywords-textrank: ## Keywords TextRank: make keywords-textrank INPUT=./data MODEL=fr_core_news_sm
	$(COMPOSE_DEV) run --rm runner \
	    python themes/enrichment/keywords/scripts/crawler_post_process_keywords.py \
	    --input $(INPUT) --mode textrank --model $(MODEL)

test-keywords:     ## KeyBERT vs KeyLLM benchmark
	$(COMPOSE_DEV) run --rm runner \
	    python themes/enrichment/keywords/scripts/test_keybert_keyllm.py

# === Semantic Search (stubs — not implemented) ==================================
semantic-index-embeddings: ## Stub (NOT IMPLEMENTED): index dense_vector embeddings
	@echo "semantic-index-embeddings: not implemented yet — see themes/semantic_search/scripts/README.md"

semantic-rerank-eval:      ## Stub (NOT IMPLEMENTED): cross-encoder rerank evaluation
	@echo "semantic-rerank-eval: not implemented yet — see themes/semantic_search/scripts/README.md"

# === Shared / Generic ===========================================================
index:             ## Index docs in ES: make index INPUT=./data INDEX=mon_index
	$(COMPOSE_DEV) run --rm runner \
	    python shared/indexer/elasticsearch_indexer.py \
	    --input $(INPUT) --index $(INDEX) \
	    --host $(ES_HOST) --user elastic --password $(ES_PASSWORD)

crawl:             ## Run the Elastic crawler (interactive prompts for config + optional output)
	@echo "Available configs in crawler/config/:"; \
	ls crawler/config/*.yml 2>/dev/null | sed 's|crawler/config/|  - |' || echo "  (none found)"; \
	printf "Config filename (relative to crawler/config/, required): " && read cfg; \
	[ -n "$$cfg" ] || { echo "ERROR: config filename is required." >&2; exit 1; }; \
	[ -f "crawler/config/$$cfg" ] || { echo "ERROR: crawler/config/$$cfg not found." >&2; exit 1; }; \
	printf "Output directory (optional, default ./data/output): " && read out; \
	bash crawler/crawl.sh -c "crawler/config/$$cfg" $${out:+-o "$$out"}

crawl-post-process: ## Post-process crawler JSON output (interactive prompts for input + output)
	@printf "Input directory (e.g. ./data/output/20-minutes-high-all): " && read inp; \
	[ -n "$$inp" ] || { echo "ERROR: input directory is required." >&2; exit 1; }; \
	[ -d "$$inp" ] || { echo "ERROR: input directory '$$inp' not found." >&2; exit 1; }; \
	printf "Output directory (e.g. ./data/output-clean/20-minutes-high-all): " && read outp; \
	[ -n "$$outp" ] || { echo "ERROR: output directory is required." >&2; exit 1; }; \
	$(COMPOSE_DEV) run --rm runner \
	    python shared/post_process/crawler_post_process.py \
	    --input "$$inp" --output_directory "$$outp"

# === Cleanup ====================================================================
clean:             ## Stop containers and DELETE volumes (model cache + ES data lost)
	@printf "\033[31mWARNING\033[0m: this will DELETE all named volumes.\n"
	@printf "Type 'yes' to continue: " && read ans && [ "$$ans" = "yes" ] || (echo "Aborted." && exit 1)
	$(COMPOSE_DEV) down -v
