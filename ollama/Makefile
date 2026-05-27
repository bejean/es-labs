# Standalone Ollama stack — autonomous & portable.
# Run from this directory:  make up       (or from repo root:  make -C ollama up)
COMPOSE = docker compose -f docker-compose.yml
MODEL  ?= llama3.2:3b

.PHONY: help up down reset pull-model logs

help:   ## List available targets
	@awk -F':.*##' '/^[a-zA-Z0-9_-]+:.*##/ { printf "  \033[36m%-6s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

up:     ## Start Ollama (GPU) + auto-pull OLLAMA_MODEL
	$(COMPOSE) up -d

down:   ## Stop the stack
	$(COMPOSE) down

reset:  ## Stop the stack and delete its volumes (downloaded models + WebUI data)
	$(COMPOSE) down -v

pull-model:   ## Pull a model into the running Ollama (MODEL=llama3.1)
	$(COMPOSE) exec ollama ollama pull $(MODEL)

logs:   ## Tail Ollama logs
	$(COMPOSE) logs -f ollama
