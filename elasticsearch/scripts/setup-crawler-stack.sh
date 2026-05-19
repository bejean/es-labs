#!/usr/bin/env bash
# Bootstrap the Elasticsearch artefacts for the crawler indexing flow.
#
# Installs (in order):
#   1. Component templates : crawler-settings, crawler-mappings-{base,ner,semantic}
#   2. Index templates     : crawler-minimal, crawler-ner, crawler-semantic
#   3. Ingest pipeline     : crawler-ner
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

echo "==> 1. Component templates"
for f in "${ROOT}"/components/crawler-*.json; do
  put "/_component_template/$(basename "$f" .json)" "$f"
done

echo "==> 2. Index templates"
put "/_index_template/crawler-minimal"  "${ROOT}/index-templates/es-crawler-template-minimal.json"
put "/_index_template/crawler-ner"      "${ROOT}/index-templates/es-crawler-template-ner.json"
put "/_index_template/crawler-semantic" "${ROOT}/index-templates/es-crawler-template-semantic.json"

echo "==> 3. Ingest pipeline NER"
put "/_ingest/pipeline/crawler-ner" "${ROOT}/pipelines/crawler-ner.json"
