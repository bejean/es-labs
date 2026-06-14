#!/usr/bin/env bash
# Bootstrap the NER crawler stack.
#
# Installs:
#   1. Base components  : crawler-settings, crawler-mappings-{en,fr}
#   2. NER mapping      : crawler-mappings-ner
#   3. Index templates  : crawl-{en,fr}-ner-template  (patterns *-crawl-ner-{en,fr})
#   4. Ingest pipeline  : crawler-ner  (default_pipeline of the templates above)
#
# Prerequisite: the NER trained model `philschmid__distilroberta-base-ner-conll2003`
# must be deployed in the cluster.

# shellcheck source=lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"   # defines ROOT = the elasticsearch/ dir

install_base_components

echo "==> NER mapping component"
put "/_component_template/crawler-mappings-ner" "${ROOT}/components/crawler-mappings-ner.json"

echo "==> Index templates (ner)"
put "/_index_template/crawl-en-ner-template" "${ROOT}/index-templates/crawl-en-ner-template.json"
put "/_index_template/crawl-fr-ner-template" "${ROOT}/index-templates/crawl-fr-ner-template.json"

echo "==> Ingest pipeline NER"
put "/_ingest/pipeline/crawler-ner" "${ROOT}/pipelines/crawler-ner.json"

echo
echo "Done. Target indices: *-crawl-ner-en / *-crawl-ner-fr"
