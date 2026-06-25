# Standalone Ollama / vLLM stack — autonomous & portable.
# Run from this directory:  make ollama-up   (or from repo root:  make -C ollama ollama-up)
# Three mutually exclusive profiles, each with its own Open WebUI + data volume:
#   ollama   → ollama   + ollama-pull + open-webui-ollama
#   vllm     → vllm     + open-webui-vllm
#   llamacpp → llamacpp + open-webui-llamacpp
COMPOSE = docker compose -f docker-compose.yml
MODEL  ?= llama3.2:3b
VLLM_CONTAINER = $${PROJECT_NAME:-eslabs}-vllm
VLLM_DIAG_IMAGE = $${VLLM_IMAGE:-vllm/vllm-openai:v0.13.0}
OLLAMA_HOST ?= laumou
OLLAMA_USER ?= dom
OLLAMA_DEST ?= ~/ollama

# Colours for the help display
BLUE   := \033[0;34m
GREEN  := \033[0;32m
YELLOW := \033[0;33m
NC     := \033[0m

.PHONY: help status logs gpu down reset push-to-remote \
	ollama-up ollama-exec ollama-restart ollama-logs ollama-logs-webui ollama-pull-model ollama-pull-all \
	vllm-up vllm-exec vllm-restart vllm-logs vllm-logs-webui vllm-cuda-check vllm-assert-config \
	llamacpp_image_build llamacpp-up llamacpp-pull llamacpp-models llamacpp-exec llamacpp-restart llamacpp-logs llamacpp-logs-webui

help:
	@printf "\n$(BLUE)Ollama / vLLM stack — make targets$(NC)\n\n"
	@printf "$(GREEN)Common:$(NC)\n"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "help" "List available targets"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "down" "Stop all profiles"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "status" "Show running services"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "logs" "Tail logs of all services"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "gpu" "Show GPU usage (nvidia-smi)"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "reset" "Stop all profiles + delete volumes"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "push-to-remote" "Rsync this dir to OLLAMA_USER@OLLAMA_HOST"
	@printf "\n$(GREEN)Ollama:$(NC)\n"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "ollama-up" "Start Ollama (GPU) + Open WebUI + auto-pull"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "ollama-exec" "Bash shell in the Ollama container"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "ollama-restart" "Restart the Ollama profile"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "ollama-logs" "Tail Ollama logs"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "ollama-logs-webui" "Tail Open WebUI (Ollama) logs"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "ollama-pull-model" "Pull a model (MODEL=llama3.1)"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "ollama-pull-all" "Pull every model in OLLAMA_MODELS"
	@printf "\n$(GREEN)vLLM:$(NC)\n"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "vllm-up" "Start vLLM (GPU) + Open WebUI"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "vllm-exec" "Bash shell in the vLLM container"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "vllm-restart" "Restart the vLLM profile"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "vllm-logs" "Tail vLLM logs"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "vllm-logs-webui" "Tail Open WebUI (vLLM) logs"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "vllm-cuda-check" "Diagnose CUDA/driver compat (Error 803)"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "vllm-assert-config" "Assert vLLM uses the repo wrapper/fix"
	@printf "\n$(GREEN)llama.cpp:$(NC)\n"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp-up" "Start llama.cpp (GPU) + Open WebUI"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp-pull" "Download the GGUF model only (init service)"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp-models" "List GGUF models in the /cache volume"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp-exec" "Bash shell in the llama.cpp container"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp-restart" "Restart the llama.cpp profile"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp-logs" "Tail llama.cpp logs"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp-logs-webui" "Tail Open WebUI (llama.cpp) logs"
	@printf "  $(YELLOW)%-18s$(NC) %s\n" "llamacpp_image_build" "Build the custom llama.cpp image (+ hf CLI)"
	@printf "\n"

status:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f

gpu:
	nvidia-smi

down:
	$(COMPOSE) --profile ollama --profile vllm --profile llamacpp down

reset:
	$(COMPOSE) --profile ollama --profile vllm --profile llamacpp down -v

push-to-remote:
	rsync -avz --progress ./ $(OLLAMA_USER)@$(OLLAMA_HOST):$(OLLAMA_DEST)/

ollama-up:
	$(COMPOSE) --profile ollama up -d --remove-orphans

ollama-exec:
	$(COMPOSE) exec ollama /bin/bash

ollama-restart:
	$(COMPOSE) --profile ollama restart

ollama-logs:
	$(COMPOSE) logs -f ollama

ollama-logs-webui:
	$(COMPOSE) logs -f open-webui-ollama

ollama-pull-model:
	$(COMPOSE) exec ollama ollama pull $(MODEL)

ollama-pull-all:
	$(COMPOSE) --profile ollama up ollama-pull

vllm-up:
	$(COMPOSE) --profile vllm up -d --remove-orphans

vllm-exec:
	$(COMPOSE) exec vllm /bin/bash

vllm-restart:
	$(COMPOSE) --profile vllm restart

vllm-logs:
	$(COMPOSE) logs -f vllm

vllm-logs-webui:
	$(COMPOSE) logs -f open-webui-vllm

llamacpp_image_build:
	$(COMPOSE) --profile llamacpp build llamacpp

llamacpp-up:
	$(COMPOSE) --profile llamacpp up -d --remove-orphans

llamacpp-pull:
	$(COMPOSE) --profile llamacpp up llamacpp-pull

llamacpp-models:
	$(COMPOSE) exec llamacpp \
		/bin/bash -lc 'ls -lh /cache/*.gguf 2>/dev/null || echo "Aucun modèle GGUF dans /cache"'

llamacpp-exec:
	$(COMPOSE) exec llamacpp /bin/bash

llamacpp-restart:
	$(COMPOSE) --profile llamacpp restart

llamacpp-logs:
	$(COMPOSE) logs -f llamacpp

llamacpp-logs-webui:
	$(COMPOSE) logs -f open-webui-llamacpp

vllm-cuda-check:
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

vllm-assert-config:
	@docker inspect $(VLLM_CONTAINER) >/dev/null 2>&1 || (echo "Conteneur $(VLLM_CONTAINER) introuvable. Lancez: make vllm-up" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{json .Config.Entrypoint}} {{json .Config.Cmd}}' | grep -q 'start-vllm.sh' || (echo "Entrypoint/Cmd invalide: start-vllm.sh absent" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{range .Mounts}}{{println .Destination}}{{end}}' | grep -q '^/usr/local/bin/start-vllm.sh$$' || (echo "Montage wrapper absent: /usr/local/bin/start-vllm.sh" && exit 1)
	@docker inspect $(VLLM_CONTAINER) --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -q '^IA_STACK_VLLM_DISABLE_CUDA_COMPAT=' || (echo "Variable IA_STACK_VLLM_DISABLE_CUDA_COMPAT absente" && exit 1)
	@echo "OK: vLLM utilise bien la configuration attendue (wrapper + IA_STACK_VLLM_DISABLE_CUDA_COMPAT)"
