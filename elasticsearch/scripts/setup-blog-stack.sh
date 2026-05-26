#!/usr/bin/env bash
# Bootstrap the Elasticsearch artefacts for the blog search prototype.
#
# Installs (in order):
#   1. Component templates  : blog-settings, blog-mappings-common, blog-mappings-en, blog-mappings-fr
#   2. Index templates      : blog-en-template, blog-fr-template
#   3. Inference endpoints  : elser-en (sparse), e5-multi (dense), rerank-en (rerank)
#   4. Ingest pipeline      : rerank-text (default_pipeline — derives rerank_text at index time)
#
# Eland-only step (FR reranker `rerank-fr`) is handled separately by
# `make blog-setup-rerank-fr` once the Hugging Face model has been imported.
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
      || echo "  WARN: _update rejected — run 'make blog-reset-inference' if you bumped num_threads"
    echo
    return
  fi
  echo "  PUT _inference/${kind}/${name}  ←  ${file##*/}  (downloading trained model — be patient)"
  curl -sS -X PUT "${ES_URL}/_inference/${kind}/${name}" "${AUTH[@]}" "${HDR[@]}" \
       --data-binary "@${file}" \
       --fail-with-body
  echo
}

echo "==> 1. Component templates"
for f in blog-settings blog-mappings-common blog-mappings-en blog-mappings-fr; do
  put "/_component_template/${f}" "${ROOT}/components/${f}.json"
done

echo "==> 2. Index templates"
put "/_index_template/blog-en-template" "${ROOT}/index-templates/blog-en-template.json"
put "/_index_template/blog-fr-template" "${ROOT}/index-templates/blog-fr-template.json"

echo "==> 3. Inference endpoints"
ensure_inference "sparse_embedding" "elser-en"  "${ROOT}/inference-endpoints/elser-en.json"
ensure_inference "text_embedding"   "e5-multi"  "${ROOT}/inference-endpoints/e5-multi.json"
ensure_inference "rerank"           "rerank-en" "${ROOT}/inference-endpoints/rerank-en.json"

echo "==> 4. Ingest pipeline"
put "/_ingest/pipeline/rerank-text" "${ROOT}/pipelines/rerank-text.json"

echo
echo "Done. Verify with:"
echo "  curl ${AUTH[*]} ${ES_URL}/_inference/_all | jq ."
echo "  curl ${AUTH[*]} ${ES_URL}/_ml/trained_models?pretty"
