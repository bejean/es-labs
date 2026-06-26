#!/usr/bin/env bash
# Bootstrap the semantic crawler stack.
#
# Installs:
#   1. Base components    : crawler-settings, crawler-mappings-{en,fr}
#   2. Semantic mappings  : crawler-mappings-semantic-{en,fr} (e5/ELSER) +
#                           crawler-mappings-semantic-m3-{en,fr} (BGE-M3)
#   3. Index templates    : crawl-{en,fr}-semantic-template (patterns crawl-semantic-{en,fr}-*) +
#                           crawl-{en,fr}-semantic-m3-template (patterns crawl-semantic-m3-{en,fr}-*)
#   4. Ingest pipeline    : rerank-text  (default_pipeline of the templates above)
#   5. Inference endpoints: elser-en (sparse), e5-multi (dense), rerank-en (rerank)
#
# The FR reranker `rerank-fr` (Eland import of bge-reranker-v2-m3) and the dense
# `bge-m3` endpoint (external `openai` service → llamacpp-embed, no Eland) are
# separate targets: `make crawl-setup-rerank-fr` and `make crawl-setup-bge-m3`.

# shellcheck source=lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"   # defines ROOT = the elasticsearch/ dir

install_base_components

echo "==> Semantic mapping components"
put "/_component_template/crawler-mappings-semantic-en" "${ROOT}/components/crawler-mappings-semantic-en.json"
put "/_component_template/crawler-mappings-semantic-fr" "${ROOT}/components/crawler-mappings-semantic-fr.json"
put "/_component_template/crawler-mappings-semantic-m3-en" "${ROOT}/components/crawler-mappings-semantic-m3-en.json"
put "/_component_template/crawler-mappings-semantic-m3-fr" "${ROOT}/components/crawler-mappings-semantic-m3-fr.json"

echo "==> Index templates (semantic)"
put "/_index_template/crawl-en-semantic-template" "${ROOT}/index-templates/crawl-en-semantic-template.json"
put "/_index_template/crawl-fr-semantic-template" "${ROOT}/index-templates/crawl-fr-semantic-template.json"
put "/_index_template/crawl-en-semantic-m3-template" "${ROOT}/index-templates/crawl-en-semantic-m3-template.json"
put "/_index_template/crawl-fr-semantic-m3-template" "${ROOT}/index-templates/crawl-fr-semantic-m3-template.json"

echo "==> Ingest pipeline rerank-text"
put "/_ingest/pipeline/rerank-text" "${ROOT}/pipelines/rerank-text.json"

echo "==> Inference endpoints"
ensure_inference "sparse_embedding" "elser-en"  "${ROOT}/inference-endpoints/elser-en.json"
ensure_inference "text_embedding"   "e5-multi"  "${ROOT}/inference-endpoints/e5-multi.json"
ensure_inference "rerank"           "rerank-en" "${ROOT}/inference-endpoints/rerank-en.json"

echo
echo "Done. Target indices: crawl-semantic-en-* / crawl-semantic-fr-*"
echo "FR reranker (optional): make crawl-setup-rerank-fr"
