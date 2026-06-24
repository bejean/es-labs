#!/bin/bash -e
# Wrapper launching the vLLM OpenAI-compatible server from the env vars set in
# docker-compose.yml. Validated fix for `Error 803` (driver/cuda-compat
# mismatch): when VLLM_DISABLE_CUDA_COMPAT=1, drop the cuda-compat ld.so config
# and refresh the linker cache *before* execing `vllm serve` (PID 1 → clean
# signals / healthcheck). See README "vLLM — dépannage Error 803".

log() {
  echo "[start-vllm] $*"
}

MODEL="${VLLM_MODEL:-Qwen/Qwen2.5-1.5B-Instruct}"
HOST="${VLLM_HOST:-0.0.0.0}"
PORT="${VLLM_PORT:-8000}"
DTYPE="${VLLM_DTYPE:-half}"
ATTENTION_BACKEND="${IA_STACK_VLLM_ATTENTION_BACKEND:-TRITON_ATTN}"
GPU_MEM_UTIL="${VLLM_GPU_MEMORY_UTILIZATION:-0.90}"
MAX_MODEL_LEN="${VLLM_MAX_MODEL_LEN:-768}"
MAX_NUM_SEQS="${VLLM_MAX_NUM_SEQS:-2}"
MAX_BATCHED_TOKENS="${VLLM_MAX_NUM_BATCHED_TOKENS:-64}"
SWAP_SPACE="${VLLM_SWAP_SPACE:-4}"
DISABLE_CUDA_COMPAT="${VLLM_DISABLE_CUDA_COMPAT:-1}"

log "NVIDIA state on container startup:"
nvidia-smi || true

log "vLLM version:"
vllm --version || true

log "Runtime config:"
log "VLLM_DISABLE_CUDA_COMPAT=${DISABLE_CUDA_COMPAT}"
log "VLLM_MODEL=${MODEL}"
log "VLLM_DTYPE=${DTYPE}"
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
  log "VLLM_DISABLE_CUDA_COMPAT=${DISABLE_CUDA_COMPAT}, keeping cuda-compat config"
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
  --swap-space="${SWAP_SPACE}"
