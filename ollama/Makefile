# Standalone Ollama / vLLM stack — autonomous & portable.
# Run from this directory:  make ollama   (or from repo root:  make -C ollama ollama)
# Two mutually exclusive profiles, each with its own Open WebUI + data volume:
#   ollama → ollama + ollama-pull + open-webui-ollama
#   vllm   → vllm   + open-webui-vllm
COMPOSE = docker compose -f docker-compose.yml
MODEL  ?= llama3.2:3b

.PHONY: help ollama vllm down reset pull-model pull-all logs-ollama logs-vllm

help:   ## List available targets
	@awk -F':.*##' '/^[a-zA-Z0-9_-]+:.*##/ { printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

ollama: ## Start Ollama (GPU) + Open WebUI + auto-pull OLLAMA_MODELS
	$(COMPOSE) --profile ollama up -d

vllm:   ## Start vLLM (GPU) + Open WebUI
	$(COMPOSE) --profile vllm up -d

down:   ## Stop both profiles
	$(COMPOSE) --profile ollama --profile vllm down

reset:  ## Stop both profiles and delete their volumes (models + WebUI data)
	$(COMPOSE) --profile ollama --profile vllm down -v

pull-model:   ## Pull a model into the running Ollama (MODEL=llama3.1)
	$(COMPOSE) exec ollama ollama pull $(MODEL)

pull-all:   ## Pull every model in OLLAMA_MODELS (re-runs the ollama-pull init service)
	$(COMPOSE) --profile ollama up ollama-pull

logs-ollama:  ## Tail Ollama logs
	$(COMPOSE) logs -f ollama

logs-vllm:    ## Tail vLLM logs
	$(COMPOSE) logs -f vllm
