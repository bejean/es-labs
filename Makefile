COMPOSE_DEV  = docker compose -f docker-compose.yml -f docker-compose.dev.yml
COMPOSE_PROD = docker compose -f docker-compose.yml -f docker-compose.prod.yml

# Default values for batch targets (override on the command line)
INPUT      ?= ./data
MODEL      ?= fr_core_news_lg
INDEX      ?= labs_default
ES_HOST    ?= http://elasticsearch:9200
ES_PASSWORD ?= elastic
PROJECT_NAME ?= eslabs

# Force bash so interactive prompts get readline (backspace, arrows, paste).
SHELL := /bin/bash

.PHONY: help build-dev build-prod up-dev up-prod up-dev-search up-prod-search \
        reload-dev-search-front \
        down logs ps shell-api shell-web \
        ner-spacy ner-transformers ner-flair ner-quality \
        keywords-keybert keywords-textrank test-keywords \
        semantic-index-embeddings semantic-rerank-eval \
        search-logs \
        crawl-setup-minimal crawl-setup-ner crawl-setup-semantic crawl-setup-rerank-fr crawl-setup-bge-m3 \
        crawl-status crawl-backfill-rerank-text crawl-reset crawl-reset-inference \
        index crawl crawl-test-url crawl-post-process stack-reset-elastic stack-reset-all

# === General ===================================================================
help:              ## List available targets, grouped by theme
	@awk -F':.*##' ' \
	  /^# === / { s=$$0; sub(/^# === */,"",s); sub(/ *=*$$/,"",s); printf "\n\033[1;33m▸ %s\033[0m\n", s; next } \
	  /^# --- / { s=$$0; sub(/^# --- */,"",s); sub(/ *-*$$/,"",s); printf "  \033[1m%s\033[0m\n", s; next } \
	  /^[a-zA-Z0-9_-]+:.*##/ { printf "    \033[36m%-26s\033[0m %s\n", $$1, $$2 } \
	' $(MAKEFILE_LIST)

# === Stack / Docker =============================================================
# --- Build ---
build-dev:         ## Build the dev image (deps + dev stage)
	$(COMPOSE_DEV) build

build-prod:        ## Build the prod image (deps + prod stage, code baked in)
	$(COMPOSE_PROD) build

# --- Lifecycle (dev) ---
define STACK_URLS
	@printf "\n\033[1;32m▸ Stack is up — access URLs:\033[0m\n"
	@printf "    \033[36m%-20s\033[0m %s\n" "Enrichment API"    "http://localhost:8000 (docs /docs)"
	@printf "    \033[36m%-20s\033[0m %s\n" "Enrichment Web UI" "http://localhost:5000"
	@printf "    \033[36m%-20s\033[0m %s\n" "Kibana"            "http://localhost:5601"
	@printf "    \033[36m%-20s\033[0m %s\n" "Elasticsearch"     "http://localhost:9200"
endef

define SEARCH_URLS
	@printf "    \033[36m%-20s\033[0m %s\n" "Search API" "http://localhost:8001 (docs /docs)"
	@printf "    \033[36m%-20s\033[0m %s\n" "Search UI"  "http://localhost:5001"
endef

up-dev:            ## Start the dev stack (ES + Kibana + API + Web, hot-reload)
	$(COMPOSE_DEV) up -d elasticsearch kibana rest_api web_app
	$(STACK_URLS)

up-prod:           ## Start the prod stack (workers, healthchecks, no hot-reload)
	$(COMPOSE_PROD) up -d elasticsearch kibana rest_api web_app
	$(STACK_URLS)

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

# === Semantic Search prototype ==================================================
# Run inside the runner container so paths resolve as /app/…
ES_URL_INTERNAL    = $(ES_HOST)
ES_PASSWORD_VALUE  = $(ES_PASSWORD)

up-dev-search:     ## Start the dev stack including search-api + search-ui
	$(COMPOSE_DEV) up -d elasticsearch kibana rest_api web_app search_api search_ui
	$(STACK_URLS)
	$(SEARCH_URLS)

up-prod-search:    ## Start the prod stack including search-api + search-ui
	$(COMPOSE_PROD) up -d elasticsearch kibana rest_api web_app search_api search_ui
	$(STACK_URLS)
	$(SEARCH_URLS)

reload-dev-search-front: ## Restart search-api + search-ui (reload code after edits)
	$(COMPOSE_DEV) restart search_api search_ui

search-logs:       ## Tail logs of search-api + search-ui
	$(COMPOSE_DEV) logs -f search_api search_ui

# === Shared / Generic ===========================================================
index:             ## Index docs in ES (interactive prompts for input + index)
	@read -e -r -p "Input directory (e.g. ./data/output-clean/my-corpus): " inp; \
	[ -n "$$inp" ] || { echo "ERROR: input directory is required." >&2; exit 1; }; \
	[ -d "$$inp" ] || { echo "ERROR: input directory '$$inp' not found." >&2; exit 1; }; \
	read -e -r -p "Elasticsearch index name (e.g. labs_default): " idx; \
	[ -n "$$idx" ] || { echo "ERROR: index name is required." >&2; exit 1; }; \
	$(COMPOSE_DEV) run --rm runner \
	    python shared/indexer/elasticsearch_indexer.py \
	    --input "$$inp" --index "$$idx" \
	    --host $(ES_HOST) --user elastic --password $(ES_PASSWORD)

crawl:             ## Run the Elastic crawler (interactive prompts for config + optional output)
	@echo "Available configs in crawler/config/:"; \
	ls crawler/config/*.yml 2>/dev/null | sed 's|crawler/config/|  - |' || echo "  (none found)"; \
	read -e -r -p "Config filename (relative to crawler/config/, required): " cfg; \
	[ -n "$$cfg" ] || { echo "ERROR: config filename is required." >&2; exit 1; }; \
	[ -f "crawler/config/$$cfg" ] || { echo "ERROR: crawler/config/$$cfg not found." >&2; exit 1; }; \
	read -e -r -p "Output directory (optional, default ./data/output): " out; \
	bash crawler/crawl.sh -c "crawler/config/$$cfg" $${out:+-o "$$out"}

crawl-test-url:    ## Test a URL via crawler urltest and pretty-print the JSON output (values truncated to 50 chars). Requires jq.
	@echo "Available configs in crawler/config/:"; \
	ls crawler/config/*.yml 2>/dev/null | sed 's|crawler/config/|  - |' || echo "  (none found)"; \
	read -e -r -p "Config filename (relative to crawler/config/, required): " cfg; \
	[ -n "$$cfg" ] || { echo "ERROR: config filename is required." >&2; exit 1; }; \
	[ -f "crawler/config/$$cfg" ] || { echo "ERROR: crawler/config/$$cfg not found." >&2; exit 1; }; \
	read -e -r -p "Test URL (required): " url; \
	[ -n "$$url" ] || { echo "ERROR: test URL is required." >&2; exit 1; }; \
	read -e -r -p "Output directory (optional, default ./data/output): " out; \
	out=$${out:-./data/output}; \
	mkdir -p "$$out"; \
	marker=$$(mktemp); \
	bash crawler/crawl.sh -c "crawler/config/$$cfg" -t "$$url" -o "$$out"; \
	latest=$$(find "$$out" -type f -name '*.json' -newer "$$marker" -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-); \
	rm -f "$$marker"; \
	[ -n "$$latest" ] || { echo "ERROR: no JSON output produced under $$out since the run started." >&2; exit 1; }; \
	echo "==> $$latest"; \
	jq 'walk(if type == "string" and length > 50 then .[0:50] + "…" else . end)' "$$latest"

crawl-post-process: ## Post-process crawler JSON output (interactive prompts for input + output + optional log)
	@read -e -r -p "Input directory (e.g. ./data/output/20-minutes-high-all): " inp; \
	[ -n "$$inp" ] || { echo "ERROR: input directory is required." >&2; exit 1; }; \
	[ -d "$$inp" ] || { echo "ERROR: input directory '$$inp' not found." >&2; exit 1; }; \
	read -e -r -p "Output directory (e.g. ./data/output-clean/20-minutes-high-all): " outp; \
	[ -n "$$outp" ] || { echo "ERROR: output directory is required." >&2; exit 1; }; \
	read -e -r -p "Log file for pages with missing fields (optional, e.g. ./data/output-clean/20-minutes-high-all-missing.log): " logf; \
	$(COMPOSE_DEV) run --rm --user "$$(id -u):$$(id -g)" runner \
	    python shared/post_process/crawler_post_process.py \
	    --input "$$inp" --output_directory "$$outp" $${logf:+--log "$$logf"}

# === Crawler indexing ===========================================================
# source (crawl) → feature (minimal | +ner | +semantic) → index target, per lang.
# Index naming: crawl-{en,fr}-* / crawl-ner-{en,fr}-* / crawl-semantic-{en,fr}-*
crawl-setup-minimal:  ## Install base components + crawl-{en,fr} templates (no pipeline)
	$(COMPOSE_DEV) run --rm \
	  -e ES_URL="$(ES_URL_INTERNAL)" -e ES_USER=elastic -e ES_PASSWORD="$(ES_PASSWORD_VALUE)" \
	  runner bash elasticsearch/scripts/setup-minimal-stack.sh

crawl-setup-ner:      ## Install base + NER mapping + crawl-{en,fr}-ner templates + crawler-ner pipeline
	$(COMPOSE_DEV) run --rm \
	  -e ES_URL="$(ES_URL_INTERNAL)" -e ES_USER=elastic -e ES_PASSWORD="$(ES_PASSWORD_VALUE)" \
	  runner bash elasticsearch/scripts/setup-ner-stack.sh

crawl-setup-semantic: ## Install base + semantic mappings + crawl-{en,fr}-semantic templates + rerank-text pipeline + inference (elser-en/e5-multi/rerank-en)
	$(COMPOSE_DEV) run --rm \
	  -e ES_URL="$(ES_URL_INTERNAL)" -e ES_USER=elastic -e ES_PASSWORD="$(ES_PASSWORD_VALUE)" \
	  runner bash elasticsearch/scripts/setup-semantic-stack.sh

crawl-setup-rerank-fr: ## Import BAAI/bge-reranker-v2-m3 via Eland (1ʳᵉ fois) + create/update rerank-fr endpoint
	@if curl -sS -o /dev/null -w '%{http_code}' -u elastic:$(ES_PASSWORD) \
	    "http://localhost:9200/_ml/trained_models/baai__bge-reranker-v2-m3" | grep -q 200; then \
	  echo "[crawl-setup-rerank-fr] modèle baai__bge-reranker-v2-m3 déjà importé — import Eland sauté (--clear-previous stopperait le déploiement et provoquerait des 409 au search). Pour forcer un ré-import : supprimer d'abord le trained model puis rejouer la cible." ; \
	else \
	  $(COMPOSE_DEV) --profile tools run --rm \
	    -e HUB_MODEL_ID=BAAI/bge-reranker-v2-m3 -e TASK_TYPE=text_similarity eland \
	    || echo "[crawl-setup-rerank-fr] Eland import non-zero — on continue vers la création de l'endpoint" ; \
	fi
	@if curl -sS -u elastic:$(ES_PASSWORD) \
	    "http://localhost:9200/_ml/trained_models/baai__bge-reranker-v2-m3/_stats" | grep -q '"state":"started"'; then \
	  echo "[crawl-setup-rerank-fr] déploiement baai__bge-reranker-v2-m3 déjà démarré" ; \
	else \
	  echo "POST _ml/trained_models/baai__bge-reranker-v2-m3/deployment/_start (alloc=1, threads=2, wait_for=started)" ; \
	  curl -sS -X POST -u elastic:$(ES_PASSWORD) \
	    "http://localhost:9200/_ml/trained_models/baai__bge-reranker-v2-m3/deployment/_start?number_of_allocations=1&threads_per_allocation=2&wait_for=started&timeout=10m" \
	    --fail-with-body || echo "[crawl-setup-rerank-fr] start non-zero (déjà démarré / en cours) — on continue" ; \
	  echo ; \
	fi
	@if curl -sS -o /dev/null -w '%{http_code}' -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/rerank/rerank-fr" | grep -q 200; then \
	  echo "PUT _inference/rerank/rerank-fr/_update" ; \
	  curl -sS -X PUT "http://localhost:9200/_inference/rerank/rerank-fr/_update" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/inference-endpoints/rerank-fr.json --fail-with-body ; \
	else \
	  echo "PUT _inference/rerank/rerank-fr" ; \
	  curl -sS -X PUT "http://localhost:9200/_inference/rerank/rerank-fr?timeout=5m" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/inference-endpoints/rerank-fr.json ; \
	fi
	@echo

crawl-setup-bge-m3: ## Import BAAI/bge-m3 via Eland (1ʳᵉ fois) + create/update bge-m3 dense endpoint (powers crawl-semantic-m3-{en,fr}-*)
	@if curl -sS -o /dev/null -w '%{http_code}' -u elastic:$(ES_PASSWORD) \
	    "http://localhost:9200/_ml/trained_models/baai__bge-m3" | grep -q 200; then \
	  echo "[crawl-setup-bge-m3] modèle baai__bge-m3 déjà importé — import Eland sauté (--clear-previous stopperait le déploiement et provoquerait des 409 au search). Pour forcer un ré-import : supprimer d'abord le trained model puis rejouer la cible." ; \
	else \
	  $(COMPOSE_DEV) --profile tools run --rm \
	    -e HUB_MODEL_ID=BAAI/bge-m3 -e TASK_TYPE=text_embedding -e MAX_MODEL_INPUT_LENGTH=512 eland \
	    || echo "[crawl-setup-bge-m3] Eland import non-zero — on continue vers la création de l'endpoint" ; \
	fi
	@if curl -sS -u elastic:$(ES_PASSWORD) \
	    "http://localhost:9200/_ml/trained_models/baai__bge-m3/_stats" | grep -q '"state":"started"'; then \
	  echo "[crawl-setup-bge-m3] déploiement baai__bge-m3 déjà démarré" ; \
	else \
	  echo "POST _ml/trained_models/baai__bge-m3/deployment/_start (alloc=1, threads=2, wait_for=started)" ; \
	  curl -sS -X POST -u elastic:$(ES_PASSWORD) \
	    "http://localhost:9200/_ml/trained_models/baai__bge-m3/deployment/_start?number_of_allocations=1&threads_per_allocation=2&wait_for=started&timeout=10m" \
	    --fail-with-body || echo "[crawl-setup-bge-m3] start non-zero (déjà démarré / en cours) — on continue" ; \
	  echo ; \
	fi
	@if curl -sS -o /dev/null -w '%{http_code}' -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/text_embedding/bge-m3" | grep -q 200; then \
	  echo "PUT _inference/text_embedding/bge-m3/_update" ; \
	  curl -sS -X PUT "http://localhost:9200/_inference/text_embedding/bge-m3/_update" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/inference-endpoints/bge-m3.json --fail-with-body ; \
	else \
	  echo "PUT _inference/text_embedding/bge-m3" ; \
	  curl -sS -X PUT "http://localhost:9200/_inference/text_embedding/bge-m3?timeout=5m" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/inference-endpoints/bge-m3.json ; \
	fi
	@echo

crawl-status:      ## Simulate the 8 crawl-* patterns and list installed crawl-* templates
	@for p in crawl-en crawl-fr crawl-ner-en crawl-ner-fr crawl-semantic-en crawl-semantic-fr crawl-semantic-m3-en crawl-semantic-m3-fr; do \
	  echo "==> Simulate $$p-x" ; \
	  curl -sS -X POST -u elastic:$(ES_PASSWORD) "http://localhost:9200/_index_template/_simulate_index/$$p-x" ; echo ; \
	done
	@echo "==> Installed crawl-* index templates" ;\
	  curl -sS -u elastic:$(ES_PASSWORD) "http://localhost:9200/_index_template/crawl-*" ; echo

crawl-backfill-rerank-text: ## Backfill rerank_text on EXISTING crawl-semantic-{en,fr}-* indices (new indices get it automatically via the rerank-text default_pipeline)
	@for lang in en fr; do \
	  if [ "$$lang" = en ]; then analyzer=english; else analyzer=french; fi; \
	  echo "==> crawl-semantic-$$lang-* : PUT _mapping rerank_text (text, $$analyzer)" ; \
	  curl -sS -X PUT -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    "http://localhost:9200/crawl-semantic-$$lang-*/_mapping" --fail-with-body \
	    -d "{\"properties\":{\"rerank_text\":{\"type\":\"text\",\"analyzer\":\"$$analyzer\"}}}" ; echo ; \
	  echo "==> crawl-semantic-$$lang-* : _update_by_query via rerank-text pipeline" ; \
	  curl -sS -X POST -u elastic:$(ES_PASSWORD) \
	    "http://localhost:9200/crawl-semantic-$$lang-*/_update_by_query?conflicts=proceed&pipeline=rerank-text" --fail-with-body ; echo ; \
	done

crawl-reset:       ## DELETE crawl indices, templates and components (asks for confirmation; inference endpoints kept)
	@printf "\033[31mWARNING\033[0m: deletes crawl-* indices, crawl-* index templates and crawler-* component templates.\n"
	@read -e -r -p "Type 'yes' to continue: " ans && [ "$$ans" = "yes" ] || (echo "Aborted." && exit 1)
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/crawl-*"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_index_template/crawl-*"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_component_template/crawler-*"
	@echo

crawl-reset-inference: ## DELETE the 5 inference endpoints (force=true) — used when bumping num_threads
	@printf "\033[31mWARNING\033[0m: deletes inference endpoints (force). Indices keep their semantic_text data but search will fail until endpoints are recreated.\n"
	@read -e -r -p "Type 'yes' to continue: " ans && [ "$$ans" = "yes" ] || (echo "Aborted." && exit 1)
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/sparse_embedding/elser-en?force=true"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/text_embedding/e5-multi?force=true"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/rerank/rerank-en?force=true"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/rerank/rerank-fr?force=true"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/text_embedding/bge-m3?force=true"
	-curl -sS -X POST -u elastic:$(ES_PASSWORD) "http://localhost:9200/_ml/trained_models/baai__bge-m3/deployment/_stop?force=true"
	-curl -sS -X POST -u elastic:$(ES_PASSWORD) "http://localhost:9200/_ml/trained_models/baai__bge-reranker-v2-m3/deployment/_stop?force=true"
	@echo "Now run: make crawl-setup-semantic && make crawl-setup-rerank-fr && make crawl-setup-bge-m3"

# === Cleanup ====================================================================
stack-reset-elastic: ## Wipe ONLY es-data + kibana-data volumes (preserves model caches) and restart ES + Kibana to renew the 30-day trial license
	@printf "\033[31mWARNING\033[0m: this will DELETE volumes $(PROJECT_NAME)-es-data and $(PROJECT_NAME)-kibana-data.\n"
	@printf "Model caches (hf-cache, flair-cache, spacy-cache) are PRESERVED.\n"
	@read -e -r -p "Type 'yes' to continue: " ans && [ "$$ans" = "yes" ] || (echo "Aborted." && exit 1)
	$(COMPOSE_DEV) stop elasticsearch kibana kibana_settings
	$(COMPOSE_DEV) rm -f elasticsearch kibana kibana_settings
	docker volume rm $(PROJECT_NAME)-es-data $(PROJECT_NAME)-kibana-data
	$(COMPOSE_DEV) up -d elasticsearch kibana
	@echo "Waiting for Elasticsearch to be healthy (timeout 90s)…"
	@for i in $$(seq 1 45); do \
	   status=$$(curl -sS -o /dev/null -w "%{http_code}" -u elastic:$(ES_PASSWORD) http://localhost:9200/_cluster/health 2>/dev/null || true); \
	   if [ "$$status" = "200" ]; then echo "Elasticsearch is up."; exit 0; fi; \
	   sleep 2; \
	 done; \
	 echo "ERROR: Elasticsearch did not become healthy within 90s." >&2; exit 1

stack-reset-all:   ## Stop containers and DELETE volumes (model cache + ES data lost)
	@printf "\033[31mWARNING\033[0m: this will DELETE all named volumes.\n"
	@read -e -r -p "Type 'yes' to continue: " ans && [ "$$ans" = "yes" ] || (echo "Aborted." && exit 1)
	$(COMPOSE_DEV) down -v
