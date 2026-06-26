#!/bin/bash -e
# Wrapper launching the llama.cpp server in **embedding mode** (llama-server
# --embedding) from the env vars set in docker-compose.yml. Mirror of
# start-llamacpp.sh but dedicated to embeddings: the GGUF model is pre-downloaded
# by the `llamacpp-embed-pull` init service into LLAMA_CACHE (mounted volume);
# this script only serves the local file via `-m` — no download at boot.
#
# CRITICAL (BGE-M3): pooling MUST be `cls`. Pooling `mean` would silently produce
# coherent-but-incomparable vectors → degraded retrieval with no error. We log the
# resolved pooling value in clear text to make a misconfiguration visible.

log() {
  echo "[start-llamacpp-embed] $*"
}

# The official llama.cpp image ships the binary at /app/llama-server (its native
# entrypoint) but /app is not on PATH; our compose clears the entrypoint, so make
# the binary resolvable here.
export PATH="/app:${PATH}"

MODEL_FILE="${EMBED_MODEL_FILE:-bge-m3-Q8_0.gguf}"
MODEL_PATH="${LLAMA_CACHE:-/cache}/${MODEL_FILE}"
ALIAS="${EMBED_MODEL_ALIAS:-bge-m3}"
POOLING="${EMBED_POOLING:-cls}"
NGL="${EMBED_NGL:-0}"
CTX_SIZE="${EMBED_CTX_SIZE:-2048}"
HOST="${EMBED_HOST:-0.0.0.0}"
PORT="${EMBED_PORT:-8090}"

log "llama-server version:"
llama-server --version || true

log "Runtime config:"
log "MODEL_PATH=${MODEL_PATH}"
log "EMBED_MODEL_ALIAS=${ALIAS}"
log "EMBED_POOLING=${POOLING}   <-- MUST be 'cls' for BGE-M3"
log "EMBED_NGL=${NGL}   (0 = CPU, 99 = full GPU offload)"
log "EMBED_CTX_SIZE=${CTX_SIZE}"

if [ ! -s "${MODEL_PATH}" ]; then
  log "ERROR: model file not found at ${MODEL_PATH}"
  log "The llamacpp-embed-pull init service should have downloaded it first."
  exit 1
fi

log "Starting llama-server (embedding mode) for model ${MODEL_PATH}"
# --embedding switches the server to embedding mode (no chat completions).
# --embd-normalize 2 applies L2 normalisation so cosine similarity is meaningful.
exec llama-server \
  -m "${MODEL_PATH}" \
  --alias "${ALIAS}" \
  --embedding \
  --pooling "${POOLING}" \
  --embd-normalize 2 \
  --host "${HOST}" \
  --port "${PORT}" \
  --n-gpu-layers "${NGL}" \
  --ctx-size "${CTX_SIZE}"
