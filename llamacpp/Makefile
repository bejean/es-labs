# Standalone llama.cpp stack — autonomous & portable.
# Run from this directory:  make llamacpp-up   (or from repo root:  make -C llamacpp llamacpp-up)
# One profile, `llamacpp`: llamacpp-pull + llamacpp + open-webui-llamacpp +
# tei-embed (TEI, BGE-M3, for Elasticsearch) + tei-rerank.
# Embedding CPU/GPU switch: `llamacpp-up` = search mode (tei-embed on CPU, GPU left
# to generation); `llamacpp-up-index` = index mode (generation stopped, tei-embed on GPU).
# LLAMACPP_TEI_GPU=1 (.env) → `llamacpp-up` runs everything at once,
# tei-embed + tei-rerank on the GPU next to llama.cpp (≥ 16 GB card, e.g. laumou).
COMPOSE = docker compose -f docker-compose.yml
COMPOSE_EMBED_GPU = docker compose -f docker-compose.yml -f docker-compose.embed-gpu.yml
# Per-machine llama.cpp all-GPU mode, read from .env (or `make llamacpp-up LLAMACPP_TEI_GPU=1`):
# 1 → llamacpp-up also puts tei-embed + tei-rerank on the GPU (≥ 16 GB card, e.g. laumou).
LLAMACPP_TEI_GPU ?= $(shell sed -n 's/^LLAMACPP_TEI_GPU=//p' .env 2>/dev/null | tail -1)
REMOTE_HOST ?= laumou
REMOTE_USER ?= dom
REMOTE_DEST ?= ~/llamacpp

# Colours for the help display
GREEN  := \033[0;32m
YELLOW := \033[0;33m
NC     := \033[0m

.PHONY: help status logs gpu down reset push-to-remote diff-remote \
	llamacpp_image_build llamacpp-up llamacpp-up-index llamacpp-pull llamacpp-models llamacpp-exec llamacpp-restart llamacpp-logs llamacpp-logs-webui \
	embed-check embed-logs

.DEFAULT_GOAL := help
help: ## List available targets
	@awk 'BEGIN {FS = ":.*?## "; printf "\n$(GREEN)llama.cpp stack — make targets$(NC)\n"} \
		/^##@/ { printf "\n$(YELLOW)%s$(NC)\n", substr($$0, 5); next } \
		/^[a-zA-Z0-9_-]+:.*?## / { printf "  $(GREEN)%-22s$(NC) %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

##@ Common
status: ## Show running services
	$(COMPOSE) ps

logs: ## Tail logs of all services
	$(COMPOSE) logs -f

gpu: ## Show GPU usage (nvidia-smi)
	nvidia-smi

down: ## Stop the stack
	$(COMPOSE) --profile llamacpp down

reset: ## Stop the stack + delete volumes
	$(COMPOSE) --profile llamacpp down -v

push-to-remote: ## Rsync this dir to REMOTE_USER@REMOTE_HOST (never .env: each host keeps its own)
	rsync -avz --progress --exclude=.env ./ $(REMOTE_USER)@$(REMOTE_HOST):$(REMOTE_DEST)/

diff-remote: ## Dry-run of push-to-remote: files it would create / overwrite on the remote (content compare, .env excluded)
	@out=$$(rsync -nrlc --itemize-changes --delete --exclude=.env ./ $(REMOTE_USER)@$(REMOTE_HOST):$(REMOTE_DEST)/) || exit $$?; \
	printf '%s\n' "$$out" | awk '{ f = $$0; sub(/^[^ ]+ +/, "", f) } \
	    /^\*deleting/ { print "  remote seul (conservé) : " f; next } \
	    /^<f\+/       { print "  nouveau                : " f; next } \
	    /^<f/         { print "  ÉCRASÉ                 : " f; n++ } \
	    END { if (!n) print "  (aucun fichier distant ne serait écrasé)" }'

##@ llama.cpp
llamacpp_image_build: ## Build the custom llama.cpp image (+ hf CLI)
	$(COMPOSE) --profile llamacpp build llamacpp

llamacpp-up: ## Start llama.cpp (GPU) + Open WebUI + tei-embed/tei-rerank (CPU, or GPU if LLAMACPP_TEI_GPU=1)
	$(if $(filter 1,$(LLAMACPP_TEI_GPU)),$(COMPOSE_EMBED_GPU),$(COMPOSE)) --profile llamacpp up -d --remove-orphans
	@echo "tei-embed / tei-rerank : $(if $(filter 1,$(LLAMACPP_TEI_GPU)),GPU (LLAMACPP_TEI_GPU=1),CPU (search mode ; index : make llamacpp-up-index))"

llamacpp-up-index: ## Index mode : stop llama.cpp + Open WebUI, recreate tei-embed on GPU (waits for :8090)
	$(COMPOSE) --profile llamacpp stop llamacpp open-webui-llamacpp
	$(COMPOSE_EMBED_GPU) --profile llamacpp up -d --no-deps --force-recreate tei-embed
	@echo "Attente de tei-embed (GPU) sur :$${EMBED_PORT:-8090} ..."
	@for i in $$(seq 1 60); do \
	  curl -fsS "http://localhost:$${EMBED_PORT:-8090}/health" >/dev/null 2>&1 \
	    && { echo "tei-embed prêt (GPU)"; exit 0; }; \
	  sleep 5; \
	done; \
	echo "ERREUR: tei-embed indisponible après ~300s" >&2; exit 1

llamacpp-pull: ## Download the GGUF model only (init service)
	$(COMPOSE) --profile llamacpp up llamacpp-pull

llamacpp-models: ## List GGUF models in the /cache volume
	$(COMPOSE) exec llamacpp \
		/bin/bash -lc 'ls -lh /cache/*.gguf 2>/dev/null || echo "Aucun modèle GGUF dans /cache"'

llamacpp-exec: ## Bash shell in the llama.cpp container
	$(COMPOSE) exec llamacpp /bin/bash

llamacpp-restart: ## Restart the llama.cpp profile
	$(COMPOSE) --profile llamacpp restart

llamacpp-logs: ## Tail llama.cpp logs
	$(COMPOSE) logs -f llamacpp

llamacpp-logs-webui: ## Tail Open WebUI (llama.cpp) logs
	$(COMPOSE) logs -f open-webui-llamacpp

##@ Embedding (tei-embed)
embed-check: ## Assert /v1/embeddings returns 1024-dim vectors (tei-embed must be healthy)
	@curl -sS http://localhost:$${EMBED_PORT:-8090}/v1/embeddings \
	  -H "Content-Type: application/json" \
	  -d '{"input":"contrat à durée déterminée","model":"bge-m3"}' \
	  | python3 -c "import sys,json;print('dims =', len(json.load(sys.stdin)['data'][0]['embedding']))"

embed-logs: ## Tail tei-embed (TEI) logs
	$(COMPOSE) logs -f tei-embed
