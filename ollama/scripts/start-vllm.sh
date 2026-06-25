#!/bin/bash -e
# Wrapper launching the vLLM OpenAI-compatible server from the env vars set in
# docker-compose.yml. Validated fix for `Error 803` (driver/cuda-compat
# mismatch): when VLLM_DISABLE_CUDA_COMPAT=1, drop the cuda-compat ld.so config
# and refresh the linker cache *before* execing `vllm serve` (PID 1 → clean
# signals / healthcheck). See README "vLLM — dépannage Error 803".

log() {
  echo "[start-vllm] $*"
}

MODEL="${IA_STACK_VLLM_MODEL:-Qwen/Qwen2.5-1.5B-Instruct}"
HOST="${IA_STACK_VLLM_HOST:-0.0.0.0}"
PORT="${IA_STACK_VLLM_PORT:-8000}"
DTYPE="${IA_STACK_VLLM_DTYPE:-half}"
ATTENTION_BACKEND="${IA_STACK_VLLM_ATTENTION_BACKEND:-TRITON_ATTN}"
GPU_MEM_UTIL="${IA_STACK_VLLM_GPU_MEMORY_UTILIZATION:-0.90}"
MAX_MODEL_LEN="${IA_STACK_VLLM_MAX_MODEL_LEN:-768}"
MAX_NUM_SEQS="${IA_STACK_VLLM_MAX_NUM_SEQS:-2}"
MAX_BATCHED_TOKENS="${IA_STACK_VLLM_MAX_NUM_BATCHED_TOKENS:-64}"
DISABLE_CUDA_COMPAT="${IA_STACK_VLLM_DISABLE_CUDA_COMPAT:-1}"
CHAT_TEMPLATE="${IA_STACK_VLLM_CHAT_TEMPLATE:-}"

log "NVIDIA state on container startup:"
nvidia-smi || true

log "vLLM version:"
vllm --version || true

log "Runtime config:"
log "IA_STACK_VLLM_DISABLE_CUDA_COMPAT=${DISABLE_CUDA_COMPAT}"
log "IA_STACK_VLLM_MODEL=${MODEL}"
log "IA_STACK_VLLM_DTYPE=${DTYPE}"
log "IA_STACK_VLLM_ATTENTION_BACKEND=${ATTENTION_BACKEND}"

log "libcuda resolution:"
ldconfig -p | grep -m1 "libcuda.so.1" || true

# Core Error 803 fix: remove the cuda-compat linker config so the container
# resolves the host driver's libcuda instead of a mismatched bundled one.
if [ "${DISABLE_CUDA_COMPAT}" = "1" ]; then
  if [ -f /etc/ld.so.conf.d/00-cuda-compat.conf ]; then
    log "Removing /etc/ld.so.conf.d/00-cuda-compat.conf"
    rm -f /etc/ld.so.conf.d/00-cuda-compat.conf
    ldconfig
  else
    log "No /etc/ld.so.conf.d/00-cuda-compat.conf found"
  fi
else
  log "IA_STACK_VLLM_DISABLE_CUDA_COMPAT=${DISABLE_CUDA_COMPAT}, keeping cuda-compat config"
fi

# Drop build-metadata env vars baked into the official vllm/vllm-openai image:
# vLLM warns about any unknown VLLM_* var at boot, and these are inert at runtime.
unset VLLM_BUILD_URL VLLM_BUILD_PIPELINE VLLM_BUILD_COMMIT VLLM_IMAGE_TAG

# GGUF guard: a GGUF may not carry a usable chat_template; without an explicit one
# vLLM falls back silently (or fails late) → wrong delimiters. Require a template
# FILE for GGUF models. HF models carry their own chat_template, so this only trips
# on *.gguf. No template is hardcoded: point IA_STACK_VLLM_CHAT_TEMPLATE at a file.
case "${MODEL}" in
  *.gguf|*.GGUF)
    if [ -z "${CHAT_TEMPLATE}" ]; then
      log "ERROR: GGUF model '${MODEL}' served without a chat template."
      log "Set IA_STACK_VLLM_CHAT_TEMPLATE to a Jinja chat-template file path."
      exit 1
    fi
    ;;
esac

CHAT_TEMPLATE_ARGS=()
if [ -n "${CHAT_TEMPLATE}" ]; then
  log "Using chat template: ${CHAT_TEMPLATE}"
  CHAT_TEMPLATE_ARGS+=(--chat-template "${CHAT_TEMPLATE}")
fi

log "Starting vLLM serve for model ${MODEL}"
exec vllm serve "${MODEL}" \
  --host="${HOST}" \
  --port="${PORT}" \
  --dtype="${DTYPE}" \
  --attention-backend="${ATTENTION_BACKEND}" \
  --gpu-memory-utilization="${GPU_MEM_UTIL}" \
  --max-model-len="${MAX_MODEL_LEN}" \
  --max-num-seqs="${MAX_NUM_SEQS}" \
  --max-num-batched-tokens="${MAX_BATCHED_TOKENS}" \
  --enforce-eager \
  "${CHAT_TEMPLATE_ARGS[@]}"
