#!/usr/bin/env bash
# Bootstrap the minimal crawler stack (no pipeline, no inference).
#
# Installs:
#   1. Base components  : crawler-settings, crawler-mappings-{en,fr}
#   2. Index templates  : crawl-{en,fr}-template   (patterns crawl-{en,fr}-*)

# shellcheck source=lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"   # defines ROOT = the elasticsearch/ dir

install_base_components

echo "==> Index templates (minimal)"
put "/_index_template/crawl-en-template" "${ROOT}/index-templates/crawl-en-template.json"
put "/_index_template/crawl-fr-template" "${ROOT}/index-templates/crawl-fr-template.json"

echo
echo "Done. Target indices: crawl-en-* / crawl-fr-*"
