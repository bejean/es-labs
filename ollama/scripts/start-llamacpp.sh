#!/bin/bash -e
# Wrapper launching the llama.cpp OpenAI-compatible server (llama-server) from
# the env vars set in docker-compose.yml. The GGUF model is **pre-downloaded** by
# the `llamacpp-pull` init service into LLAMA_CACHE (mounted volume); this script
# only serves the local file via `-m` — no download at boot. No cuda-compat fix
# needed here (that was specific to the vLLM image).

log() {
  echo "[start-llamacpp] $*"
}

# The official llama.cpp image ships the binary at /app/llama-server (its native
# entrypoint) but /app is not on PATH; our compose clears the entrypoint, so make
# the binary resolvable here.
export PATH="/app:${PATH}"

MODEL_FILE="${LLAMACPP_MODEL_FILE:-qwen2.5-1.5b-instruct-q4_k_m.gguf}"
MODEL_PATH="${LLAMA_CACHE:-/cache}/${MODEL_FILE}"
ALIAS="${LLAMACPP_ALIAS:-qwen2.5-1.5b}"
NGL="${LLAMACPP_NGL:-99}"
CTX_SIZE="${LLAMACPP_CTX_SIZE:-4096}"
PARALLEL="${LLAMACPP_PARALLEL:-4}"
HOST="${LLAMACPP_HOST:-0.0.0.0}"
PORT="${LLAMACPP_PORT:-8080}"

# --ctx-size is the TOTAL context, split across the --parallel slots. To keep
# LLAMACPP_CTX_SIZE meaning "context per request", derive the total here.
TOTAL_CTX=$(( CTX_SIZE * PARALLEL ))

log "NVIDIA state on container startup:"
nvidia-smi || true

log "llama-server version:"
llama-server --version || true

log "Runtime config:"
log "MODEL_PATH=${MODEL_PATH}"
log "LLAMACPP_ALIAS=${ALIAS}"
log "LLAMACPP_NGL=${NGL}"
log "LLAMACPP_CTX_SIZE=${CTX_SIZE}"
log "LLAMACPP_PARALLEL=${PARALLEL}"
log "TOTAL_CTX=${TOTAL_CTX} (CTX_SIZE×PARALLEL)"

if [ ! -s "${MODEL_PATH}" ]; then
  log "ERROR: model file not found at ${MODEL_PATH}"
  log "The llamacpp-pull init service should have downloaded it first."
  exit 1
fi

log "Starting llama-server for model ${MODEL_PATH}"
# --cont-batching is on by default in llama-server; passed explicitly to document
# the intent (continuous batching across the --parallel slots), per the docs.
# --jinja runs the GGUF's embedded chat_template instead of llama-server's legacy
# heuristic template detection (fragile, silent on a wrong family). Required for
# correct Gemma rendering: <start_of_turn>/<end_of_turn>, a single BOS, and
# server-side system-role folding.
exec llama-server \
  -m "${MODEL_PATH}" \
  --alias "${ALIAS}" \
  --host "${HOST}" \
  --port "${PORT}" \
  --n-gpu-layers "${NGL}" \
  --parallel "${PARALLEL}" \
  --cont-batching \
  --jinja \
  -c "${TOTAL_CTX}"
