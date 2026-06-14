#!/usr/bin/env bash
# Bootstrap the semantic crawler stack.
#
# Installs:
#   1. Base components    : crawler-settings, crawler-mappings-{en,fr}
#   2. Semantic mappings  : crawler-mappings-semantic-{en,fr}
#   3. Index templates    : crawl-{en,fr}-semantic-template  (patterns crawl-semantic-{en,fr}-*)
#   4. Ingest pipeline    : rerank-text  (default_pipeline of the templates above)
#   5. Inference endpoints: elser-en (sparse), e5-multi (dense), rerank-en (rerank)
#
# The FR reranker `rerank-fr` (Eland import of bge-reranker-v2-m3) is a separate
# target: `make crawl-setup-rerank-fr`.

# shellcheck source=lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"   # defines ROOT = the elasticsearch/ dir

install_base_components

echo "==> Semantic mapping components"
put "/_component_template/crawler-mappings-semantic-en" "${ROOT}/components/crawler-mappings-semantic-en.json"
put "/_component_template/crawler-mappings-semantic-fr" "${ROOT}/components/crawler-mappings-semantic-fr.json"

echo "==> Index templates (semantic)"
put "/_index_template/crawl-en-semantic-template" "${ROOT}/index-templates/crawl-en-semantic-template.json"
put "/_index_template/crawl-fr-semantic-template" "${ROOT}/index-templates/crawl-fr-semantic-template.json"

echo "==> Ingest pipeline rerank-text"
put "/_ingest/pipeline/rerank-text" "${ROOT}/pipelines/rerank-text.json"

echo "==> Inference endpoints"
ensure_inference "sparse_embedding" "elser-en"  "${ROOT}/inference-endpoints/elser-en.json"
ensure_inference "text_embedding"   "e5-multi"  "${ROOT}/inference-endpoints/e5-multi.json"
ensure_inference "rerank"           "rerank-en" "${ROOT}/inference-endpoints/rerank-en.json"

echo
echo "Done. Target indices: crawl-semantic-en-* / crawl-semantic-fr-*"
echo "FR reranker (optional): make crawl-setup-rerank-fr"
