#!/usr/bin/env bash
# Snapshot the crawl-* data indices + export the cluster config that the restore
# path needs (templates, inference audit, pipelines, Kibana data views).
#
# NON-destructive: registers the fs snapshot repository (idempotent), takes a
# comprehensive snapshot (include_global_state + all feature states) and writes
# an artifacts bundle under $ARTIFACTS_DIR. See stack-restore-elastic.sh for the
# surgical, indices-only restore that consumes this bundle.
#
# Env (all overridable from the Makefile target):
#   ES_URL, ES_USER, ES_PASSWORD   — cluster + auth (see lib.sh)
#   KBN_URL                        — Kibana base URL (data-view export)
#   SNAPSHOT_REPO                  — fs repo name (registered here)
#   REPO_PATH                      — path.repo location inside the ES container
#   INDICES                        — index pattern to snapshot (e.g. crawl-*)
#   ARTIFACTS_DIR                  — output directory for the config bundle

# shellcheck source=lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"   # set -euo pipefail, AUTH, HDR, put(), ROOT

KBN_URL="${KBN_URL:-http://localhost:5601}"
SNAPSHOT_REPO="${SNAPSHOT_REPO:-backup}"
REPO_PATH="${REPO_PATH:-/backup}"
INDICES="${INDICES:-crawl-*}"
ARTIFACTS_DIR="${ARTIFACTS_DIR:-./backup-artifacts}"
TS="$(date +%Y%m%d-%H%M%S)"

have_jq() { command -v jq >/dev/null 2>&1; }

# Extract a value from a JSON string (arg $1) using a Python expression over the
# parsed object `d`. Guaranteed available (python3 is a hard dep of this repo).
json_get() {
  python3 -c 'import sys,json; d=json.load(sys.stdin); print(eval(sys.argv[1]))' "$1"
}

# GET a cluster endpoint and save the raw JSON to a file.
es_get_file() {
  local path="$1" out="$2"
  echo "  GET ${path}  →  ${out##*/}"
  curl -sS "${ES_URL}${path}" "${AUTH[@]}" --fail-with-body -o "${out}"
}

# curl against Kibana with the CSRF header it requires.
kbn_curl() {
  curl -sS "${AUTH[@]}" -H 'kbn-xsrf: true' "$@"
}

echo "==> [1/6] Artifacts dir: ${ARTIFACTS_DIR}"
mkdir -p "${ARTIFACTS_DIR}"

echo "==> [2/6] Register snapshot repository '${SNAPSHOT_REPO}' (fs → ${REPO_PATH})"
curl -sS -X PUT "${ES_URL}/_snapshot/${SNAPSHOT_REPO}" "${AUTH[@]}" "${HDR[@]}" --fail-with-body \
  -d "{\"type\":\"fs\",\"settings\":{\"location\":\"${REPO_PATH}\"}}"
echo

echo "==> [3/6] Snapshot 'snap-${TS}' (indices='${INDICES}', global_state + feature_states)"
snap_resp="$(curl -sS -X PUT \
  "${ES_URL}/_snapshot/${SNAPSHOT_REPO}/snap-${TS}?wait_for_completion=true" \
  "${AUTH[@]}" "${HDR[@]}" --fail-with-body \
  -d "{\"indices\":\"${INDICES}\",\"include_global_state\":true,\"feature_states\":[\"*\"]}")"
snap_state="$(printf '%s' "${snap_resp}" | json_get 'd["snapshot"]["state"]')"
if [[ "${snap_state}" != "SUCCESS" ]]; then
  echo "ERROR: snapshot state is '${snap_state}' (expected SUCCESS). Full response:" >&2
  printf '%s\n' "${snap_resp}" >&2
  exit 1
fi
snap_indices_json="$(printf '%s' "${snap_resp}" | json_get 'json.dumps(d["snapshot"]["indices"])')"
echo "    OK: state=SUCCESS, indices captured: ${snap_indices_json}"

echo "==> [4/6] Export cluster config → ${ARTIFACTS_DIR}/"
es_get_file "/_component_template"  "${ARTIFACTS_DIR}/component_templates.json"
es_get_file "/_index_template"      "${ARTIFACTS_DIR}/index_templates.json"
es_get_file "/_inference/_all"      "${ARTIFACTS_DIR}/inference.json"   # audit record only (api_key redacted)
es_get_file "/_ingest/pipeline"     "${ARTIFACTS_DIR}/pipelines.json"

echo "==> [5/6] Export Kibana data views (index-patterns) → dataviews.ndjson"
# Tolerant: the ES snapshot is already safe; don't void the backup if Kibana is
# down. Restore likewise skips the import when the file is absent.
if kbn_curl -X POST "${KBN_URL}/api/saved_objects/_export" \
     -H 'Content-Type: application/json' \
     -d '{"type":["index-pattern"],"includeReferencesDeep":true}' \
     -o "${ARTIFACTS_DIR}/dataviews.ndjson"; then
  echo "    wrote ${ARTIFACTS_DIR}/dataviews.ndjson"
else
  echo "    WARNING: Kibana export failed (Kibana down at ${KBN_URL}?) — data views not backed up" >&2
  rm -f "${ARTIFACTS_DIR}/dataviews.ndjson"
fi

echo "==> [6/6] Manifest → manifest.json"
es_version="$(curl -sS "${ES_URL}/" "${AUTH[@]}" --fail-with-body | json_get 'd["version"]["number"]')"
python3 - "${ARTIFACTS_DIR}/manifest.json" <<PY
import json, sys
manifest = {
    "snapshot": "snap-${TS}",
    "ts": "${TS}",
    "es_version": "${es_version}",
    "indices": ${snap_indices_json},
    "repo": "${SNAPSHOT_REPO}",
}
with open(sys.argv[1], "w") as fh:
    fh.write(json.dumps(manifest, indent=2) + "\n")
PY
echo "    wrote ${ARTIFACTS_DIR}/manifest.json (snapshot=snap-${TS}, es_version=${es_version})"

echo
echo "Backup complete. Restore with: make stack-restore-elastic"
