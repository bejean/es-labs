#!/bin/bash
# Wrapper launching the vLLM OpenAI-compatible server from the env vars set in
# docker-compose.yml. Forces the attention backend (GPU compat) then execs
# `vllm serve` so it stays PID 1 (clean signal handling / healthcheck).
set -euo pipefail

# Attention backend forced for GPU compatibility (e.g. TRITON_ATTN on Turing).
export VLLM_ATTENTION_BACKEND="${IA_STACK_VLLM_ATTENTION_BACKEND:-TRITON_ATTN}"

echo "== vLLM start =="
echo "model=${VLLM_MODEL} backend=${VLLM_ATTENTION_BACKEND} dtype=${VLLM_DTYPE}"
echo "max_model_len=${VLLM_MAX_MODEL_LEN} max_num_seqs=${VLLM_MAX_NUM_SEQS}"

exec vllm serve "${VLLM_MODEL}" \
  --host "${VLLM_HOST:-0.0.0.0}" \
  --port "${VLLM_PORT:-8000}" \
  --dtype "${VLLM_DTYPE:-half}" \
  --gpu-memory-utilization "${VLLM_GPU_MEMORY_UTILIZATION:-0.90}" \
  --max-model-len "${VLLM_MAX_MODEL_LEN:-768}" \
  --max-num-seqs "${VLLM_MAX_NUM_SEQS:-2}" \
  --max-num-batched-tokens "${VLLM_MAX_NUM_BATCHED_TOKENS:-64}" \
  --swap-space "${VLLM_SWAP_SPACE:-4}"
