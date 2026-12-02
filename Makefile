# docker-compose.search-proxy.yml (OpenSearch + Solr) est toujours chargé, mais
# ses services sont derrière des profils : seules les cibles *-proxy les démarrent ;
# down / ps / logs / stack-reset-all activent les profils pour les inclure.
COMPOSE_DEV  = docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.search-proxy.yml
COMPOSE_PROD = docker compose -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.search-proxy.yml
PROXY_PROFILES = --profile opensearch --profile solr

# Default values for batch targets (override on the command line)
INPUT      ?= ./data
MODEL      ?= fr_core_news_lg
INDEX      ?= labs_default
ES_HOST    ?= http://elasticsearch:9200
ES_PASSWORD ?= elastic
BULK_SIZE   ?=
CONCURRENT  ?=
REFRESH_INTERVAL ?=
PROJECT_NAME ?= eslabs

# Backup / Restore (override on the command line)
ES_URL          ?= http://localhost:9200
KBN_URL         ?= http://localhost:5601
SNAPSHOT_REPO   ?= backup
REPO_PATH       ?= /backup
INDICES         ?= crawl-*
ARTIFACTS_DIR   ?= ./backup-artifacts

# Crawler checkout (fork bejean/crawler, branch lab/1.1-fix579) used by crawler-image
CRAWLER_SRC ?= ../../ElasticStack/crawler

# Force bash so interactive prompts get readline (backspace, arrows, paste).
SHELL := /bin/bash

.PHONY: help build-dev build-prod up-dev up-prod up-dev-search up-prod-search up-dev-proxy up-prod-proxy \
        reload-dev-search-front infer-local infer-remote \
        down logs ps shell-api shell-web \
        ner-spacy ner-transformers ner-flair ner-quality \
        keywords-keybert keywords-textrank test-keywords \
        semantic-index-embeddings semantic-rerank-eval \
        search-logs \
        crawl-setup-minimal crawl-setup-ner crawl-setup-semantic crawl-setup-rerank crawl-setup-bge-m3 \
        crawl-status crawl-diagnosis crawl-backfill-rerank-text crawl-reset crawl-reset-inference \
        index crawl crawl-test-url crawl-post-process crawler-image stack-reset-elastic stack-reset-all \
        stack-backup-elastic stack-restore-elastic docs-schemas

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
	@printf "    \033[36m%-20s\033[0m %s\n" "Enrichment API"    "http://localhost:8002 (docs /docs)"
	@printf "    \033[36m%-20s\033[0m %s\n" "Enrichment Web UI" "http://localhost:5000"
	@printf "    \033[36m%-20s\033[0m %s\n" "Kibana"            "http://localhost:5601"
	@printf "    \033[36m%-20s\033[0m %s\n" "Elasticsearch"     "http://localhost:9200"
endef

define SEARCH_URLS
	@printf "    \033[36m%-20s\033[0m %s\n" "Search API" "http://localhost:8001 (docs /docs)"
	@printf "    \033[36m%-20s\033[0m %s\n" "Search Web UI"  "http://localhost:5001"
endef

define PROXY_URLS
	@printf "    \033[36m%-20s\033[0m %s\n" "OpenSearch" "http://localhost:9201"
	@printf "    \033[36m%-20s\033[0m %s\n" "OS Dashboards" "http://localhost:5602"
	@printf "    \033[36m%-20s\033[0m %s\n" "Solr"       "http://localhost:8983/solr/#/crawl"
endef

# Stack IA séparée (llamacpp/docker-compose.yml : LLM, tei-embed, tei-rerank) :
# ni démarrée par les cibles up-*, ni arrêtée par down.
define LLAMACPP_UP_REMINDER
	@printf "\n\033[1;33m⚠ Stack IA (LLM, TEI embed/rerank) non gérée ici\033[0m — si elle tourne en local, la démarrer :\n"
	@printf "    make -C llamacpp llamacpp-up\n"
endef

define LLAMACPP_DOWN_REMINDER
	@printf "\n\033[1;33m⚠ Stack IA (LLM, TEI embed/rerank) toujours active si lancée en local\033[0m — l'arrêter :\n"
	@printf "    make -C llamacpp down\n"
endef

up-dev:            ## Start the dev stack (ES + Kibana + API + Web, hot-reload)
	$(COMPOSE_DEV) up -d elasticsearch kibana rest_api web_app
	$(STACK_URLS)
	$(LLAMACPP_UP_REMINDER)

up-prod:           ## Start the prod stack (workers, healthchecks, no hot-reload)
	$(COMPOSE_PROD) up -d elasticsearch kibana rest_api web_app
	$(STACK_URLS)
	$(LLAMACPP_UP_REMINDER)

down:              ## Stop and remove containers (OpenSearch + Solr included; not the llamacpp AI stack)
	$(COMPOSE_DEV) $(PROXY_PROFILES) down
	$(LLAMACPP_DOWN_REMINDER)

logs:              ## Follow logs for all services
	$(COMPOSE_DEV) $(PROXY_PROFILES) logs -f

ps:                ## List running services
	$(COMPOSE_DEV) $(PROXY_PROFILES) ps

# --- Interactive shells (dev) ---
shell-api:         ## Open a bash shell inside the rest_api container
	$(COMPOSE_DEV) exec rest_api bash

shell-web:         ## Open a bash shell inside the web_app container
	$(COMPOSE_DEV) exec web_app bash

# --- Inference backend switch (infer-host DNS alias) ---
infer-local:       ## Pointer infer-host vers la stack locale (gateway labs-net)
	sed -i 's/^INFER_IP=.*/INFER_IP=172.30.0.1/' .env
	$(COMPOSE_DEV) up -d dns-infer
	$(COMPOSE_DEV) restart elasticsearch search_api

infer-remote:      ## Pointer infer-host vers laumou (IP résolue à la volée)
	@ip=$$(getent hosts laumou | awk '{print $$1}') ; \
	  test -n "$$ip" || { echo "laumou introuvable (DNS/hosts)"; exit 1; } ; \
	  echo "infer-host → laumou ($$ip)" ; \
	  sed -i "s/^INFER_IP=.*/INFER_IP=$$ip/" .env
	$(COMPOSE_DEV) up -d dns-infer
	$(COMPOSE_DEV) restart elasticsearch search_api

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
up-dev-search:     ## Start the dev stack including search-api + search-ui
	$(COMPOSE_DEV) up -d elasticsearch kibana rest_api web_app search_api search_ui
	$(STACK_URLS)
	$(SEARCH_URLS)
	$(LLAMACPP_UP_REMINDER)

up-prod-search:    ## Start the prod stack including search-api + search-ui
	$(COMPOSE_PROD) up -d elasticsearch kibana rest_api web_app search_api search_ui
	$(STACK_URLS)
	$(SEARCH_URLS)
	$(LLAMACPP_UP_REMINDER)

# --- search_proxy (docs/specs-search-multi-backend.md) ---
up-dev-proxy:      ## Start the dev search stack + OpenSearch (+ Dashboards) + Solr (search_proxy)
	$(COMPOSE_DEV) up -d elasticsearch kibana rest_api web_app search_api search_ui opensearch opensearch-dashboards solr
	$(STACK_URLS)
	$(SEARCH_URLS)
	$(PROXY_URLS)
	$(LLAMACPP_UP_REMINDER)

up-prod-proxy:     ## Start the prod search stack + OpenSearch (+ Dashboards) + Solr (search_proxy)
	$(COMPOSE_PROD) up -d elasticsearch kibana rest_api web_app search_api search_ui opensearch opensearch-dashboards solr
	$(STACK_URLS)
	$(SEARCH_URLS)
	$(PROXY_URLS)
	$(LLAMACPP_UP_REMINDER)

reload-dev-search-front: ## Restart search-api + search-ui (reload code after edits)
	$(COMPOSE_DEV) restart search_api search_ui

search-logs:       ## Tail logs of search-api + search-ui
	$(COMPOSE_DEV) logs -f search_api search_ui

# === Shared / Generic ===========================================================
index:             ## Index docs in ES (prompts interactifs ; surchargeables en CLI : INPUT INDEX BULK_SIZE CONCURRENT REFRESH_INTERVAL)
	@inp=""; [ "$(origin INPUT)" = "command line" ] && inp="$(INPUT)"; \
	[ -n "$$inp" ] || read -e -r -p "Input directory (e.g. ./data/output-clean/my-corpus): " inp; \
	[ -n "$$inp" ] || { echo "ERROR: input directory is required." >&2; exit 1; }; \
	[ -d "$$inp" ] || { echo "ERROR: input directory '$$inp' not found." >&2; exit 1; }; \
	idx=""; [ "$(origin INDEX)" = "command line" ] && idx="$(INDEX)"; \
	[ -n "$$idx" ] || read -e -r -p "Elasticsearch index name (e.g. labs_default): " idx; \
	[ -n "$$idx" ] || { echo "ERROR: index name is required." >&2; exit 1; }; \
	bs="$(BULK_SIZE)"; [ -n "$$bs" ] || read -e -r -p "Bulk size (default 10): " bs; bs=$${bs:-10}; \
	cc="$(CONCURRENT)"; [ -n "$$cc" ] || read -e -r -p "Concurrent batches (default 1): " cc; cc=$${cc:-1}; \
	ri="$(REFRESH_INTERVAL)"; [ -n "$$ri" ] || read -e -r -p "Refresh interval during bulk (default -1 = disabled): " ri; ri=$${ri:--1}; \
	$(COMPOSE_DEV) run --rm runner \
	    python shared/indexer/elasticsearch_indexer.py \
	    --input "$$inp" --index "$$idx" \
	    --host $(ES_HOST) --user elastic --password $(ES_PASSWORD) \
	    --bulk_size "$$bs" --concurrent "$$cc" --refresh-interval "$$ri"

crawler-image:     ## Build the crawler image used by crawl/crawl-test-url from CRAWLER_SRC (default ../../ElasticStack/crawler, branch lab/1.1-fix579)
	bash crawler/crawl.sh -b "$(CRAWLER_SRC)"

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
	ES_URL=http://localhost:9200 ES_USER=elastic ES_PASSWORD=$(ES_PASSWORD) \
	  bash elasticsearch/scripts/setup-minimal-stack.sh

crawl-setup-ner:      ## Install base + NER mapping + crawl-{en,fr}-ner templates + crawler-ner pipeline
	ES_URL=http://localhost:9200 ES_USER=elastic ES_PASSWORD=$(ES_PASSWORD) \
	  bash elasticsearch/scripts/setup-ner-stack.sh

crawl-setup-semantic: ## Install base + semantic mappings + crawl-{en,fr}-semantic templates + rerank-text pipeline + inference (elser-en/e5-multi)
	ES_URL=http://localhost:9200 ES_USER=elastic ES_PASSWORD=$(ES_PASSWORD) \
	  bash elasticsearch/scripts/setup-semantic-stack.sh

crawl-setup-rerank: ## (Re)create rerank-fr + rerank-en as EXTERNAL endpoints (hugging_face → tei-rerank infer-host:8091, bge-reranker-v2-m3); stops the old ES-ML deployments
	@echo "==> [1/2] Remove the old endpoints — service type changes elasticsearch→hugging_face, so no in-place _update (deleting an ES-ML endpoint stops its deployment; the Eland trained model is kept)"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/rerank/rerank-fr?force=true" ; echo
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/rerank/rerank-en?force=true" ; echo
	@echo "==> [2/2] Create the external endpoints (ES validates by calling tei-rerank now: make -C llamacpp llamacpp-up, or infer-remote)"
	curl -sS -X PUT "http://localhost:9200/_inference/rerank/rerank-fr?timeout=5m" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/inference-endpoints/rerank-fr.json --fail-with-body ; echo
	curl -sS -X PUT "http://localhost:9200/_inference/rerank/rerank-en?timeout=5m" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/inference-endpoints/rerank-en.json --fail-with-body
	@echo

crawl-setup-bge-m3: ## (Re)create the EXTERNAL bge-m3 endpoint (openai → tei-embed:8090); drops the old internal Eland backend; + installs the m3 templates (crawler-mappings-semantic-m3-{en,fr} + crawl-{en,fr}-semantic-m3-template) (powers crawl-semantic-m3-{en,fr}-*)
	@echo "==> [1/4] Assert the embedding service returns 1024-dim vectors (tei-embed must be healthy)"
	@dims=$$(curl -sS http://localhost:8090/v1/embeddings \
	    -H 'Content-Type: application/json' \
	    -d '{"input":"contrat à durée déterminée","model":"bge-m3"}' \
	    | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data'][0]['embedding']))" 2>/dev/null) ; \
	  if [ "$$dims" != "1024" ]; then \
	    echo "ERROR: embedding service did not return 1024 dims (got '$$dims'). Is tei-embed up? (make -C llamacpp llamacpp-up && make -C llamacpp embed-check)" >&2 ; \
	    exit 1 ; \
	  fi ; \
	  echo "    OK: 1024 dims"
	@echo "==> [2/4] Remove any old INTERNAL bge-m3 backend (endpoint + Eland trained model) — service type changes elasticsearch→openai, so no in-place _update"
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_inference/text_embedding/bge-m3?force=true" ; echo
	-curl -sS -X POST   -u elastic:$(ES_PASSWORD) "http://localhost:9200/_ml/trained_models/baai__bge-m3/deployment/_stop?force=true" ; echo
	-curl -sS -X DELETE -u elastic:$(ES_PASSWORD) "http://localhost:9200/_ml/trained_models/baai__bge-m3" ; echo
	@echo "==> [3/4] Create the external bge-m3 endpoint (openai → infer-host:8090 via dns-infer; ES validates by calling the service now)"
	curl -sS -X PUT "http://localhost:9200/_inference/text_embedding/bge-m3?timeout=5m" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/inference-endpoints/bge-m3.json --fail-with-body
	@echo
	@echo "==> [4/4] Install the m3 templates (now that bge-m3 exists, the semantic_text bbq_hnsw index_options validate)"
	curl -sS -X PUT "http://localhost:9200/_component_template/crawler-mappings-semantic-m3-en" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/components/crawler-mappings-semantic-m3-en.json --fail-with-body ; echo
	curl -sS -X PUT "http://localhost:9200/_component_template/crawler-mappings-semantic-m3-fr" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/components/crawler-mappings-semantic-m3-fr.json --fail-with-body ; echo
	curl -sS -X PUT "http://localhost:9200/_index_template/crawl-en-semantic-m3-template" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/index-templates/crawl-en-semantic-m3-template.json --fail-with-body ; echo
	curl -sS -X PUT "http://localhost:9200/_index_template/crawl-fr-semantic-m3-template" \
	    -u elastic:$(ES_PASSWORD) -H 'Content-Type: application/json' \
	    --data-binary @elasticsearch/index-templates/crawl-fr-semantic-m3-template.json --fail-with-body ; echo
	@echo

crawl-status:      ## Simulate the 8 crawl-* patterns and list installed crawl-* templates
	@for p in crawl-en crawl-fr crawl-ner-en crawl-ner-fr crawl-semantic-en crawl-semantic-fr crawl-semantic-m3-en crawl-semantic-m3-fr; do \
	  echo "==> Simulate $$p-x" ; \
	  curl -sS -X POST -u elastic:$(ES_PASSWORD) "http://localhost:9200/_index_template/_simulate_index/$$p-x" ; echo ; \
	done
	@echo "==> Installed crawl-* index templates" ;\
	  curl -sS -u elastic:$(ES_PASSWORD) "http://localhost:9200/_index_template/crawl-*" ; echo

crawl-diagnosis:   ## Check inference endpoints required by CRAWL_INDEX_{EN,FR} indices (semantic_text + rerank modes) are available
	@ES_URL=http://localhost:9200 ES_USER=elastic ES_PASSWORD=$(ES_PASSWORD) ENV_FILE=.env \
	  python3 elasticsearch/scripts/diagnose-inference.py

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
	@echo "Now run: make crawl-setup-semantic && make crawl-setup-rerank && make crawl-setup-bge-m3"

# === Documentation ==============================================================
docs-schemas:      ## Render the Mermaid diagrams of docs/search-multi-backend-schemas.md to PNG (needs mmdc + Chromium)
	python3 docs/tools/render_mermaid.py docs/search-multi-backend-schemas.md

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

stack-reset-all:   ## Stop containers and DELETE volumes (model cache + ES/OpenSearch/Solr data lost)
	@printf "\033[31mWARNING\033[0m: this will DELETE all named volumes.\n"
	@read -e -r -p "Type 'yes' to continue: " ans && [ "$$ans" = "yes" ] || (echo "Aborted." && exit 1)
	$(COMPOSE_DEV) $(PROXY_PROFILES) down -v

# === Backup / Restore ===========================================================
# Comprehensive backup (snapshot + config bundle), surgical indices-only restore.
# Requires the path.repo=/backup + es-backup compose wiring to be applied.
stack-backup-elastic:  ## Snapshot (crawl-*) + export templates/inference/pipelines/dataviews — no destruction
	ES_URL=$(ES_URL) ES_USER=elastic ES_PASSWORD=$(ES_PASSWORD) KBN_URL=$(KBN_URL) \
	  SNAPSHOT_REPO=$(SNAPSHOT_REPO) REPO_PATH=$(REPO_PATH) INDICES='$(INDICES)' \
	  ARTIFACTS_DIR=$(ARTIFACTS_DIR) \
	  bash elasticsearch/scripts/stack-backup-elastic.sh

stack-restore-elastic: ## Repopulate a NEW cluster in dependency order (trial→inference→indices→dataviews)
	ES_URL=$(ES_URL) ES_USER=elastic ES_PASSWORD=$(ES_PASSWORD) KBN_URL=$(KBN_URL) \
	  SNAPSHOT_REPO=$(SNAPSHOT_REPO) REPO_PATH=$(REPO_PATH) \
	  ARTIFACTS_DIR=$(ARTIFACTS_DIR) MAKE='$(MAKE)' \
	  bash elasticsearch/scripts/stack-restore-elastic.sh
