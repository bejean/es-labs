# Standalone Ollama / vLLM stack — autonomous & portable.
# Run from this directory:  make ollama-up   (or from repo root:  make -C ollama ollama-up)
# Three mutually exclusive generation profiles, each with its own Open WebUI +
# data volume, and each paired with the SAME shared `tei-embed` embedder (TEI,
# BGE-M3) for Elasticsearch.
#   ollama   → ollama   + ollama-pull + open-webui-ollama + tei-embed
#   vllm     → vllm     + open-webui-vllm                  + tei-embed
#   llamacpp → llamacpp + open-webui-llamacpp              + tei-embed
# Embedding CPU/GPU switch: `*-up` = search mode (tei-embed on CPU, GPU left to
# generation); `*-up-index` = index mode (generation stopped, tei-embed on GPU).
# llama.cpp only: LLAMACPP_TEI_GPU=1 (.env) → `llamacpp-up` runs everything at once,
# tei-embed + tei-rerank on the GPU next to llama.cpp (≥ 16 GB card, e.g. laumou).
COMPOSE = docker compose -f docker-compose.yml
COMPOSE_EMBED_GPU = docker compose -f docker-compose.yml -f docker-compose.embed-gpu.yml
# Per-machine llama.cpp all-GPU mode, read from .env (or `make llamacpp-up LLAMACPP_TEI_GPU=1`):
# 1 → llamacpp-up also puts tei-embed + tei-rerank on the GPU (≥ 16 GB card, e.g. laumou).
LLAMACPP_TEI_GPU ?= $(shell sed -n 's/^LLAMACPP_TEI_GPU=//p' .env 2>/dev/null | tail -1)
MODEL  ?= llama3.2:3b
VLLM_CONTAINER = $${PROJECT_NAME:-eslabs}-vllm
VLLM_DIAG_IMAGE = $${VLLM_IMAGE:-vllm/vllm-openai:v0.13.0}
OLLAMA_HOST ?= laumou
OLLAMA_USER ?= dom
OLLAMA_DEST ?= ~/ollama

# Colours for the help display
GREEN  := \033[0;32m
YELLOW := \033[0;33m
NC     := \033[0m

.PHONY: help status logs gpu down reset push-to-remote diff-remote \
	ollama-up ollama-up-index ollama-exec ollama-restart ollama-logs ollama-logs-webui ollama-pull-model ollama-pull-all \
	vllm-up vllm-up-index vllm-exec vllm-restart vllm-logs vllm-logs-webui vllm-cuda-check vllm-assert-config \
	llamacpp_image_build llamacpp-up llamacpp-up-index llamacpp-pull llamacpp-models llamacpp-exec llamacpp-restart llamacpp-logs llamacpp-logs-webui \
	embed-check embed-logs

.DEFAULT_GOAL := help
help: ## List available targets
	@awk 'BEGIN {FS = ":.*?## "; printf "\n$(GREEN)Ollama / vLLM stack — make targets$(NC)\n"} \
		/^##@/ { printf "\n$(YELLOW)%s$(NC)\n", substr($$0, 5); next } \
		/^[a-zA-Z0-9_-]+:.*?## / { printf "  $(GREEN)%-22s$(NC) %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

##@ Common
status: ## Show running services
	$(COMPOSE) ps

logs: ## Tail logs of all services
	$(COMPOSE) logs -f

gpu: ## Show GPU usage (nvidia-smi)
	nvidia-smi

down: ## Stop all profiles
	$(COMPOSE) --profile ollama --profile vllm --profile llamacpp down

reset: ## Stop all profiles + delete volumes
	$(COMPOSE) --profile ollama --profile vllm --profile llamacpp down -v

push-to-remote: ## Rsync this dir to OLLAMA_USER@OLLAMA_HOST (never .env: each host keeps its own)
	rsync -avz --progress --exclude=.env ./ $(OLLAMA_USER)@$(OLLAMA_HOST):$(OLLAMA_DEST)/

diff-remote: ## Dry-run of push-to-remote: files it would create / overwrite on the remote (content compare, .env excluded)
	@out=$$(rsync -nrlc --itemize-changes --delete --exclude=.env ./ $(OLLAMA_USER)@$(OLLAMA_HOST):$(OLLAMA_DEST)/) || exit $$?; \
	printf '%s\n' "$$out" | awk '{ f = $$0; sub(/^[^ ]+ +/, "", f) } \
	    /^\*deleting/ { print "  remote seul (conservé) : " f; next } \
	    /^>f\+/       { print "  nouveau                : " f; next } \
	    /^>f/         { print "  ÉCRASÉ                 : " f; n++ } \
	    END { if (!n) print "  (aucun fichier distant ne serait écrasé)" }'

##@ Ollama
ollama-up: ## Start Ollama (GPU) + Open WebUI + auto-pull + tei-embed (CPU) — search mode
	$(COMPOSE) --profile ollama up -d --remove-orphans

ollama-up-index: ## Index mode : stop Ollama + Open WebUI, recreate tei-embed on GPU (waits for :8090)
	$(COMPOSE) --profile ollama stop ollama open-webui-ollama
	$(COMPOSE_EMBED_GPU) --profile ollama up -d --no-deps --force-recreate tei-embed
	@echo "Attente de tei-embed (GPU) sur :$${EMBED_PORT:-8090} ..."
	@for i in $$(seq 1 60); do \
	  curl -fsS "http://localhost:$${EMBED_PORT:-8090}/health" >/dev/null 2>&1 \
	    && { echo "tei-embed prêt (GPU)"; exit 0; }; \
	  sleep 5; \
	done; \
	echo "ERREUR: tei-embed indisponible après ~300s" >&2; exit 1

ollama-exec: ## Bash shell in the Ollama container
	$(COMPOSE) exec ollama /bin/bash

ollama-restart: ## Restart the Ollama profile
	$(COMPOSE) --profile ollama restart

ollama-logs: ## Tail Ollama logs
	$(COMPOSE) logs -f ollama

ollama-logs-webui: ## Tail Open WebUI (Ollama) logs
	$(COMPOSE) logs -f open-webui-ollama

ollama-pull-model: ## Pull a model (MODEL=llama3.1)
	$(COMPOSE) exec ollama ollama pull $(MODEL)

ollama-pull-all: ## Pull every model in OLLAMA_MODELS
	$(COMPOSE) --profile ollama up ollama-pull

##@ vLLM
vllm-up: ## Start vLLM (GPU) + Open WebUI + tei-embed (CPU) — search mode
	$(COMPOSE) --profile vllm up -d --remove-orphans

vllm-up-index: ## Index mode : stop vLLM + Open WebUI, recreate tei-embed on GPU (waits for :8090)
	$(COMPOSE) --profile vllm stop vllm open-webui-vllm
	$(COMPOSE_EMBED_GPU) --profile vllm up -d --no-deps --force-recreate tei-embed
	@echo "Attente de tei-embed (GPU) sur :$${EMBED_PORT:-8090} ..."
	@for i in $$(seq 1 60); do \
	  curl -fsS "http://localhost:$${EMBED_PORT:-8090}/health" >/dev/null 2>&1 \
	    && { echo "tei-embed prêt (GPU)"; exit 0; }; \
	  sleep 5; \
	done; \
	echo "ERREUR: tei-embed indisponible après ~300s" >&2; exit 1

vllm-exec: ## Bash shell in the vLLM container
	$(COMPOSE) exec vllm /bin/bash

vllm-restart: ## Restart the vLLM profile
	$(COMPOSE) --profile vllm restart

vllm-logs: ## Tail vLLM logs
	$(COMPOSE) logs -f vllm

vllm-logs-webui: ## Tail Open WebUI (vLLM) logs
	$(COMPOSE) logs -f open-webui-vllm

vllm-cuda-check: ## Diagnose CUDA/driver compat (Error 803)
	@echo "1) Host nvidia-smi"
	@nvidia-smi
	@echo "2) GPU visible from the reference CUDA image (CUDA_DIAG_IMAGE)"
	@docker run --rm --gpus all $${CUDA_DIAG_IMAGE:-nvidia/cuda:13.1.1-base-ubuntu24.04} nvidia-smi
	@echo "3) GPU visible from the configured vLLM image (VLLM_IMAGE)"
	@docker run --rm --gpus all $(VLLM_DIAG_IMAGE) nvidia-smi
	@echo "4) CUDA version seen by PyTorch in the vLLM image"
	@docker run --rm --gpus all $(VLLM_DIAG_IMAGE) \
		python3 -c "import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda)"
	@echo "5) libcuda.so.1 resolution in the vLLM image"
	@docker run --rm --gpus all $(VLLM_DIAG_IMAGE) \
		/bin/bash -lc "ldconfig -p | grep -m1 'libcuda.so.1' || (echo 'libcuda.so.1 introuvable' && exit 1)"

vllm-assert-config: ## Assert vLLM uses the repo wrapper/fix
	@docker inspect $(VLLM_CONTAINER) >/dev/null 2>&1 || (echo "Conteneur $(VLLM_CONTAINER) introuvable. Lancez: make vllm-up" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{json .Config.Entrypoint}} {{json .Config.Cmd}}' | grep -q 'start-vllm.sh' || (echo "Entrypoint/Cmd invalide: start-vllm.sh absent" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{range .Mounts}}{{println .Destination}}{{end}}' | grep -q '^/usr/local/bin/start-vllm.sh$$' || (echo "Montage wrapper absent: /usr/local/bin/start-vllm.sh" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -q '^IA_STACK_VLLM_DISABLE_CUDA_COMPAT=' || (echo "Variable IA_STACK_VLLM_DISABLE_CUDA_COMPAT absente" && exit 1)
	@echo "OK: vLLM utilise bien la configuration attendue (wrapper + IA_STACK_VLLM_DISABLE_CUDA_COMPAT)"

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

##@ Embedding (tei-embed — shared)
embed-check: ## Assert /v1/embeddings returns 1024-dim vectors (tei-embed must be healthy)
	@curl -sS http://localhost:$${EMBED_PORT:-8090}/v1/embeddings \
	  -H "Content-Type: application/json" \
	  -d '{"input":"contrat à durée déterminée","model":"bge-m3"}' \
	  | python3 -c "import sys,json;print('dims =', len(json.load(sys.stdin)['data'][0]['embedding']))"

embed-logs: ## Tail tei-embed (TEI) logs
	$(COMPOSE) logs -f tei-embed
