#!/bin/bash -e
# Init-service downloader for the llama.cpp GGUF model. Run by the `llamacpp-pull`
# service before `llamacpp` starts: it fetches the GGUF into the mounted volume
# (LLAMA_CACHE) so `start-llamacpp.sh` only ever serves a local file (-m), never
# downloads at boot. Idempotent: skips if the file is already present.

# Explicit: compose runs `bash <script>`, which ignores the shebang `-e`, so a
# failed curl (404/401) used to fall through to a bogus "download complete".
set -euo pipefail

log() {
  echo "[download-llamacpp] $*"
}

REPO="${LLAMACPP_MODEL_REPO:-Qwen/Qwen2.5-1.5B-Instruct-GGUF}"
FILE="${LLAMACPP_MODEL_FILE:-qwen2.5-1.5b-instruct-q4_k_m.gguf}"
CACHE="${LLAMA_CACHE:-/cache}"
DEST="${CACHE}/${FILE}"
URL="https://huggingface.co/${REPO}/resolve/main/${FILE}"

# Idempotent: a non-empty file already in the cache means nothing to do.
if [ -s "${DEST}" ]; then
  log "model already present at ${DEST} — skipping download"
  exit 0
fi

# Auth header only when a token is set (needed for gated repos; the default
# repo here is public so it stays empty).
TOKEN="${HF_TOKEN:-}"
AUTH_ARGS=()
if [ -n "${TOKEN}" ]; then
  AUTH_ARGS=(-H "Authorization: Bearer ${TOKEN}")
fi

log "downloading ${URL}"
log "          -> ${DEST}"
curl -fL --retry 3 --retry-delay 2 "${AUTH_ARGS[@]}" -o "${DEST}.part" "${URL}"
mv "${DEST}.part" "${DEST}"
log "download complete: ${DEST}"
