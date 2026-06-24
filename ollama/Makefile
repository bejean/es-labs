# Standalone Ollama / vLLM stack — autonomous & portable.
# Run from this directory:  make ollama-up   (or from repo root:  make -C ollama ollama-up)
# Two mutually exclusive profiles, each with its own Open WebUI + data volume:
#   ollama → ollama + ollama-pull + open-webui-ollama
#   vllm   → vllm   + open-webui-vllm
COMPOSE = docker compose -f docker-compose.yml
MODEL  ?= llama3.2:3b
VLLM_CONTAINER = $${PROJECT_NAME:-eslabs}-vllm
VLLM_DIAG_IMAGE = $${VLLM_IMAGE:-vllm/vllm-openai:v0.13.0}

.PHONY: help ollama-up vllm-up ollama-exec vllm-exec down reset pull-model pull-all logs-ollama logs-vllm vllm-cuda-check vllm-assert-config

help:   ## List available targets
	@awk -F':.*##' '/^[a-zA-Z0-9_-]+:.*##/ { printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

ollama-up: ## Start Ollama (GPU) + Open WebUI + auto-pull OLLAMA_MODELS
	$(COMPOSE) --profile ollama up -d

vllm-up:   ## Start vLLM (GPU) + Open WebUI
	$(COMPOSE) --profile vllm up -d

ollama-exec:   ## Open a bash shell in the running Ollama container
	$(COMPOSE) exec ollama /bin/bash

vllm-exec:   ## Open a bash shell in the running vLLM container
	$(COMPOSE) exec vllm /bin/bash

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

vllm-cuda-check:   ## Diagnose CUDA/driver compat for vLLM (Error 803)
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

vllm-assert-config:   ## Assert the running vLLM container uses the repo wrapper/fix
	@docker inspect $(VLLM_CONTAINER) >/dev/null 2>&1 || (echo "Conteneur $(VLLM_CONTAINER) introuvable. Lancez: make vllm-up" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{json .Config.Entrypoint}} {{json .Config.Cmd}}' | grep -q 'start-vllm.sh' || (echo "Entrypoint/Cmd invalide: start-vllm.sh absent" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{range .Mounts}}{{println .Destination}}{{end}}' | grep -q '^/usr/local/bin/start-vllm.sh$$' || (echo "Montage wrapper absent: /usr/local/bin/start-vllm.sh" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -q '^VLLM_DISABLE_CUDA_COMPAT=' || (echo "Variable VLLM_DISABLE_CUDA_COMPAT absente" && exit 1)
	@echo "OK: vLLM utilise bien la configuration attendue (wrapper + VLLM_DISABLE_CUDA_COMPAT)"
