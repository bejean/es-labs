#!/bin/bash -e
# Send an identical sentinel `messages` to one OpenAI-compatible backend and help
# locate the SERVER-RENDERED prompt in its logs, to verify chat-template delimiters
# after a model or config change. Replays the same payload across backends so the
# only variable is the server-side template.
#
# Prereqs to SEE the rendered prompt (enable, restart the service, then read logs):
#   - llama.cpp : add `--verbose-prompt` to start-llamacpp.sh, restart container
#   - Ollama    : set `OLLAMA_DEBUG=1` on the ollama service, restart
#   - vLLM      : raise log level / `--max-log-len 0`, restart
#
# Usage: probe-chat-template.sh <backend> <model> [--with-system]
#   backend ∈ {llamacpp|vllm|ollama}  (ports 8080/8000/11434 on PROBE_HOST)
#   model   = the served model name/alias (e.g. gemma-3-4b-it-Q4_K_M, qwen2.5:14b)
#   --with-system : also send a short `role: system` turn, to observe whether the
#                   server folds it (Gemma/Mistral) or keeps it native (Qwen/Llama).
# Env: PROBE_HOST (default host.docker.internal), PROBE_SENTINEL (default below).

HOST="${PROBE_HOST:-host.docker.internal}"
SENTINEL="${PROBE_SENTINEL:-PING_SENTINEL_7F3A}"   # rare token, easy to grep in logs

backend="${1:?usage: probe-chat-template.sh <llamacpp|vllm|ollama> <model> [--with-system]}"
model="${2:?missing model name}"
with_system="${3:-}"

case "${backend}" in
  llamacpp) port=8080; logsvc=llamacpp ;;
  vllm)     port=8000; logsvc=vllm ;;
  ollama)   port=11434; logsvc=ollama ;;
  *) echo "unknown backend: ${backend}" >&2; exit 1 ;;
esac

if [ "${with_system}" = "--with-system" ]; then
  messages="[{\"role\":\"system\",\"content\":\"${SENTINEL}_SYS\"},{\"role\":\"user\",\"content\":\"${SENTINEL}\"}]"
else
  messages="[{\"role\":\"user\",\"content\":\"${SENTINEL}\"}]"
fi

echo "== Sending sentinel to ${backend} (${HOST}:${port}, model=${model}) =="
curl -s "http://${HOST}:${port}/v1/chat/completions" \
  -H 'Content-Type: application/json' \
  -d "{\"model\":\"${model}\",\"messages\":${messages},\"max_tokens\":1,\"temperature\":0}" \
  >/dev/null || { echo "request failed" >&2; exit 1; }

echo "== Inspect the rendered prompt around the sentinel: =="
echo "  docker compose -f ollama/docker-compose.yml logs --tail=200 ${logsvc} | grep -n -A30 '${SENTINEL}'"
