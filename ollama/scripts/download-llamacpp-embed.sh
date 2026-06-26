#!/bin/bash -e
# Init-service downloader for the embedding GGUF model. Run by the
# `llamacpp-embed-pull` service before `llamacpp-embed` starts: it fetches the
# GGUF into the mounted volume (LLAMA_CACHE) so start-llamacpp-embed.sh only ever
# serves a local file (-m), never downloads at boot. Idempotent: skips if the
# file is already present.
#
# Mirror of download-llamacpp.sh, plus a GGUF integrity guard: an embedding model
# whose dimensions don't match the ES inference endpoint fails indexing, so a
# corrupt/truncated download must be caught here rather than surfacing as opaque
# ES errors later.

log() {
  echo "[download-llamacpp-embed] $*"
}

REPO="${EMBED_MODEL_REPO:-gpustack/bge-m3-GGUF}"
FILE="${EMBED_MODEL_FILE:-bge-m3-Q8_0.gguf}"
CACHE="${LLAMA_CACHE:-/cache}"
DEST="${CACHE}/${FILE}"
URL="https://huggingface.co/${REPO}/resolve/main/${FILE}"

# Validate that DEST is a plausible GGUF: starts with the "GGUF" magic bytes and
# is not implausibly small (a real BGE-M3 Q8_0 is ~600 MB; anything < 1 MB is an
# error page or truncated download).
verify_gguf() {
  local f="$1"
  local magic size
  magic="$(head -c 4 "${f}" 2>/dev/null || true)"
  if [ "${magic}" != "GGUF" ]; then
    log "ERROR: ${f} does not start with the GGUF magic bytes (got '${magic}')"
    return 1
  fi
  size="$(stat -c '%s' "${f}" 2>/dev/null || echo 0)"
  if [ "${size}" -lt 1000000 ]; then
    log "ERROR: ${f} is implausibly small (${size} bytes) — likely a truncated download or error page"
    return 1
  fi
  log "GGUF check OK (magic=GGUF, size=${size} bytes)"
  return 0
}

# Idempotent: a valid GGUF already in the cache means nothing to do.
if [ -s "${DEST}" ]; then
  if verify_gguf "${DEST}"; then
    log "model already present at ${DEST} — skipping download"
    exit 0
  fi
  log "existing file failed the GGUF check — re-downloading"
  rm -f "${DEST}"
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

verify_gguf "${DEST}" || { log "download failed integrity check"; rm -f "${DEST}"; exit 1; }
log "download complete: ${DEST}"
