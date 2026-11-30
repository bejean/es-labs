#!/bin/bash -e
# Send a sentinel `messages` to the llama.cpp server (OpenAI-compatible) and help
# locate the SERVER-RENDERED prompt in its logs, to verify chat-template delimiters
# after a model or config change.
#
# Prereq to SEE the rendered prompt: add `--verbose-prompt` to start-llamacpp.sh,
# restart the container, then read the logs.
#
# Usage: probe-chat-template.sh <model> [--with-system]
#   model   = the served model name/alias (e.g. gemma-3-4b-it-Q4_K_M), port 8080 on PROBE_HOST
#   --with-system : also send a short `role: system` turn, to observe whether the
#                   server folds it (Gemma/Mistral) or keeps it native (Qwen/Llama).
# Env: PROBE_HOST (default host.docker.internal), PROBE_SENTINEL (default below).

HOST="${PROBE_HOST:-host.docker.internal}"
SENTINEL="${PROBE_SENTINEL:-PING_SENTINEL_7F3A}"   # rare token, easy to grep in logs

model="${1:?usage: probe-chat-template.sh <model> [--with-system]}"
with_system="${2:-}"
port=8080

if [ "${with_system}" = "--with-system" ]; then
  messages="[{\"role\":\"system\",\"content\":\"${SENTINEL}_SYS\"},{\"role\":\"user\",\"content\":\"${SENTINEL}\"}]"
else
  messages="[{\"role\":\"user\",\"content\":\"${SENTINEL}\"}]"
fi

echo "== Sending sentinel to llama.cpp (${HOST}:${port}, model=${model}) =="
curl -s "http://${HOST}:${port}/v1/chat/completions" \
  -H 'Content-Type: application/json' \
  -d "{\"model\":\"${model}\",\"messages\":${messages},\"max_tokens\":1,\"temperature\":0}" \
  >/dev/null || { echo "request failed" >&2; exit 1; }

echo "== Inspect the rendered prompt around the sentinel: =="
echo "  docker compose -f llamacpp/docker-compose.yml logs --tail=200 llamacpp | grep -n -A30 '${SENTINEL}'"
