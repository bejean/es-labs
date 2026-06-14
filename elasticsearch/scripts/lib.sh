#!/usr/bin/env bash
# Shared helpers for the crawler stack bootstrap scripts.
#
# Sourced by setup-minimal-stack.sh / setup-ner-stack.sh / setup-semantic-stack.sh.
# All PUTs are idempotent (upsert); every script re-installs the base components
# it depends on.
#
# Env vars (override on the CLI):
#   ES_URL       — defaults to http://localhost:9200
#   ES_USER      — defaults to "elastic"
#   ES_PASSWORD  — required when security is enabled

set -euo pipefail

ES_URL="${ES_URL:-http://localhost:9200}"
ES_USER="${ES_USER:-elastic}"
ES_PASSWORD="${ES_PASSWORD:?ES_PASSWORD must be set}"
AUTH=(-u "${ES_USER}:${ES_PASSWORD}")
HDR=(-H 'Content-Type: application/json')

# ROOT = the elasticsearch/ directory (parent of scripts/).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

put() {
  # Usage: put <relative-url> <json-file>
  local url="$1" file="$2"
  echo "  PUT ${url}  ←  ${file##*/}"
  curl -sS -X PUT "${ES_URL}${url}" "${AUTH[@]}" "${HDR[@]}" \
       --data-binary "@${file}" \
       --fail-with-body
  echo
}

ensure_inference() {
  # Usage: ensure_inference <kind> <name> <json-file>
  local kind="$1" name="$2" file="$3"
  local code
  code="$(curl -sS -o /dev/null -w '%{http_code}' "${AUTH[@]}" \
            "${ES_URL}/_inference/${kind}/${name}")"
  if [[ "$code" == "200" ]]; then
    echo "  POST _inference/${kind}/${name}/_update  ←  ${file##*/}"
    curl -sS -X POST "${ES_URL}/_inference/${kind}/${name}/_update" "${AUTH[@]}" "${HDR[@]}" \
         --data-binary "@${file}" \
         --fail-with-body \
      || echo "  WARN: _update rejected — run 'make crawl-reset-inference' if you bumped num_threads"
    echo
    return
  fi
  echo "  PUT _inference/${kind}/${name}  ←  ${file##*/}  (downloading trained model — be patient)"
  curl -sS -X PUT "${ES_URL}/_inference/${kind}/${name}" "${AUTH[@]}" "${HDR[@]}" \
       --data-binary "@${file}" \
       --fail-with-body
  echo
}

install_base_components() {
  # PUT the settings + EN/FR base mappings every feature stack depends on.
  echo "==> Base components (settings + EN/FR base mappings)"
  put "/_component_template/crawler-settings"    "${ROOT}/components/crawler-settings.json"
  put "/_component_template/crawler-mappings-en" "${ROOT}/components/crawler-mappings-en.json"
  put "/_component_template/crawler-mappings-fr" "${ROOT}/components/crawler-mappings-fr.json"
}
