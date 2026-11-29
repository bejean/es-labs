#!/usr/bin/env bash
# Repopulate a NEW Elasticsearch cluster (fresh UUID after a volume wipe) from a
# stack-backup-elastic.sh bundle, in strict dependency order:
#   trial license → inference endpoints → readiness gate → data indices → data views.
#
# Deliberately SURGICAL: restores only the crawl-* data indices
# (include_global_state:false, feature_states:[]). Templates, the rerank-text
# pipeline and all inference endpoints are rebuilt from the authoritative repo
# JSON via the canonical crawl-setup-* targets — not replayed from the snapshot's
# global state (which would clobber the freshly-created endpoints and re-import
# the redacted bge-m3 config). See the plan/README "comprehensive backup /
# surgical restore" decision.
#
# Env (all overridable from the Makefile target):
#   ES_URL, ES_USER, ES_PASSWORD   — cluster + auth (see lib.sh)
#   KBN_URL                        — Kibana base URL (data-view import)
#   SNAPSHOT_REPO                  — fs repo name (re-registered here)
#   REPO_PATH                      — path.repo location inside the ES container
#   ARTIFACTS_DIR                  — bundle directory written by the backup
#   MAKE                           — the make binary (for the inference targets)

# shellcheck source=lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"   # set -euo pipefail, AUTH, HDR, put(), ROOT

KBN_URL="${KBN_URL:-http://localhost:5601}"
SNAPSHOT_REPO="${SNAPSHOT_REPO:-backup}"
REPO_PATH="${REPO_PATH:-/backup}"
ARTIFACTS_DIR="${ARTIFACTS_DIR:-./backup-artifacts}"
MAKE="${MAKE:-make}"
MANIFEST="${ARTIFACTS_DIR}/manifest.json"

# ES-hosted trained models whose deployment must be 'started' before a
# semantic_text index can be searched. bge-m3 is external (openai) — no
# deployment — and is verified by a plain endpoint GET instead; so are the rerankers
# rerank-fr / rerank-en (external hugging_face → tei-rerank).
ES_HOSTED_MODELS=(.elser_model_2 .multilingual-e5-small)

json_get() {  # eval a Python expr over JSON on stdin (object `d`)
  python3 -c 'import sys,json; d=json.load(sys.stdin); print(eval(sys.argv[1]))' "$1"
}
json_get_file() {  # eval a Python expr over a JSON file (object `d`)
  python3 -c 'import sys,json; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2"
}
http_code() {  # HTTP status of a GET on the cluster
  curl -sS -o /dev/null -w '%{http_code}' "${AUTH[@]}" "${ES_URL}$1"
}
kbn_curl() { curl -sS "${AUTH[@]}" -H 'kbn-xsrf: true' "$@"; }

# --- 1. Wait for Elasticsearch to be reachable (yellow) --------------------------
echo "==> [1/8] Wait for Elasticsearch at ${ES_URL} (timeout ~90s)"
reachable=false
for _ in $(seq 1 45); do
  code="$(curl -sS -o /dev/null -w '%{http_code}' "${AUTH[@]}" \
    "${ES_URL}/_cluster/health?wait_for_status=yellow&timeout=60s" 2>/dev/null || true)"
  if [[ "${code}" == "200" ]]; then reachable=true; echo "    cluster is up (yellow+)"; break; fi
  sleep 2
done
if [[ "${reachable}" != true ]]; then
  echo "ERROR: Elasticsearch did not become reachable within ~90s." >&2
  exit 1
fi

# --- 2. Trial license (tolerant: compose already sets self_generated=trial) ------
echo "==> [2/8] Start trial license (tolerant)"
curl -sS -X POST "${ES_URL}/_license/start_trial?acknowledge=true" "${AUTH[@]}" || true
echo

# --- 3. Re-register the snapshot repository (config is lost on a volume wipe) -----
echo "==> [3/8] Register snapshot repository '${SNAPSHOT_REPO}' (fs → ${REPO_PATH})"
curl -sS -X PUT "${ES_URL}/_snapshot/${SNAPSHOT_REPO}" "${AUTH[@]}" "${HDR[@]}" --fail-with-body \
  -d "{\"type\":\"fs\",\"settings\":{\"location\":\"${REPO_PATH}\"}}"
echo

# --- 4. Inference endpoints via the canonical idempotent targets ------------------
echo "==> [4/8] Rebuild inference endpoints (crawl-setup-semantic/rerank/bge-m3)"
"${MAKE}" crawl-setup-semantic crawl-setup-rerank crawl-setup-bge-m3

# --- 5. Deployment readiness gate ------------------------------------------------
echo "==> [5/8] Wait for trained-model deployments to be 'started'"
model_started() {
  local id="$1"
  curl -sS "${ES_URL}/_ml/trained_models/${id}/_stats" "${AUTH[@]}" 2>/dev/null | python3 -c '
import sys, json
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(1)
for s in d.get("trained_model_stats", []):
    for n in (s.get("deployment_stats") or {}).get("nodes", []):
        if (n.get("routing_state") or {}).get("routing_state") == "started":
            sys.exit(0)
sys.exit(1)
'
}
for model in "${ES_HOSTED_MODELS[@]}"; do
  ok=false
  for _ in $(seq 1 36); do            # ~180s per model
    if model_started "${model}"; then ok=true; break; fi
    sleep 5
  done
  if [[ "${ok}" != true ]]; then
    echo "ERROR: trained model '${model}' did not reach routing_state=started." >&2
    exit 1
  fi
  echo "    ${model}: started"
done
bge_code="$(http_code "/_inference/text_embedding/bge-m3")"
if [[ "${bge_code}" != "200" ]]; then
  echo "ERROR: external bge-m3 endpoint not available (HTTP ${bge_code})." >&2
  exit 1
fi
echo "    bge-m3 (external openai): available"

# --- 6. Restore the data indices (surgical, replayable) --------------------------
echo "==> [6/8] Resolve snapshot to restore"
if [[ -f "${MANIFEST}" ]]; then
  SNAP="$(json_get_file "${MANIFEST}" 'd["snapshot"]')"
  INDICES_JSON="$(json_get_file "${MANIFEST}" 'json.dumps(d["indices"])')"
  echo "    from manifest: snapshot=${SNAP}"
else
  echo "    manifest absent — falling back to latest snapshot in repo '${SNAPSHOT_REPO}'"
  all_resp="$(curl -sS "${ES_URL}/_snapshot/${SNAPSHOT_REPO}/_all" "${AUTH[@]}" --fail-with-body)"
  SNAP="$(printf '%s' "${all_resp}" | python3 -c 'import sys,json
d=json.load(sys.stdin); s=sorted(d["snapshots"],key=lambda x:x.get("start_time_in_millis",0))
print(s[-1]["snapshot"])')"
  INDICES_JSON="$(printf '%s' "${all_resp}" | python3 -c 'import sys,json
d=json.load(sys.stdin); s=sorted(d["snapshots"],key=lambda x:x.get("start_time_in_millis",0))
print(json.dumps(s[-1]["indices"]))')"
  echo "    resolved snapshot=${SNAP}"
fi

mapfile -t IDX_LIST < <(printf '%s' "${INDICES_JSON}" | python3 -c 'import sys,json;[print(i) for i in json.load(sys.stdin)]')
if [[ "${#IDX_LIST[@]}" -eq 0 ]]; then
  echo "ERROR: snapshot '${SNAP}' lists no indices to restore." >&2
  exit 1
fi

echo "==> Delete pre-existing target indices (no-op on a fresh cluster; makes replay safe)"
for idx in "${IDX_LIST[@]}"; do
  if [[ "$(http_code "/${idx}")" == "200" ]]; then
    echo "    DELETE ${idx}"
    curl -sS -X DELETE "${ES_URL}/${idx}" "${AUTH[@]}" --fail-with-body; echo
  fi
done

echo "==> Restore ${#IDX_LIST[@]} index(es) from ${SNAPSHOT_REPO}/${SNAP}"
restore_resp="$(curl -sS -X POST \
  "${ES_URL}/_snapshot/${SNAPSHOT_REPO}/${SNAP}/_restore?wait_for_completion=true" \
  "${AUTH[@]}" "${HDR[@]}" --fail-with-body \
  -d "{\"indices\":${INDICES_JSON},\"include_global_state\":false,\"feature_states\":[]}")"
failed="$(printf '%s' "${restore_resp}" | json_get 'd["snapshot"]["shards"]["failed"]')"
if [[ "${failed}" != "0" ]]; then
  echo "ERROR: restore reported ${failed} failed shard(s). Full response:" >&2
  printf '%s\n' "${restore_resp}" >&2
  exit 1
fi
echo "    OK: all shards restored (0 failed)"

# --- 7. Kibana data views --------------------------------------------------------
echo "==> [7/8] Import Kibana data views (overwrite)"
if [[ -s "${ARTIFACTS_DIR}/dataviews.ndjson" ]]; then
  # Tolerant: ES data is already restored; don't fail the run if Kibana is down.
  if kbn_curl -X POST "${KBN_URL}/api/saved_objects/_import?overwrite=true" \
       -F "file=@${ARTIFACTS_DIR}/dataviews.ndjson"; then
    echo
  else
    echo "    WARNING: Kibana import failed (Kibana down at ${KBN_URL}?) — data views not restored" >&2
  fi
else
  echo "    (no dataviews.ndjson in ${ARTIFACTS_DIR} — skipping)"
fi

# --- 8. Final checks -------------------------------------------------------------
echo "==> [8/8] Final checks"
count="$(curl -sS "${ES_URL}/${IDX_LIST[0]}/_count" "${AUTH[@]}" --fail-with-body | json_get 'd["count"]')"
echo "    ${IDX_LIST[0]}/_count = ${count}"
if [[ "${count}" -le 0 ]]; then
  echo "ERROR: restored index '${IDX_LIST[0]}' is empty." >&2
  exit 1
fi

sem_idx=""
for idx in "${IDX_LIST[@]}"; do
  case "${idx}" in crawl-semantic-*) sem_idx="${idx}"; break;; esac
done
if [[ -n "${sem_idx}" ]]; then
  echo "    semantic_text control query on ${sem_idx} (field body_semantic)"
  hits="$(curl -sS -X POST "${ES_URL}/${sem_idx}/_search" "${AUTH[@]}" "${HDR[@]}" --fail-with-body \
    -d '{"size":1,"query":{"semantic":{"field":"body_semantic","query":"test"}}}' \
    | json_get 'd["hits"]["total"]["value"]')"
  echo "    semantic query returned hits.total=${hits} (inference path answered)"
else
  echo "    (no crawl-semantic-* index restored — skipping semantic control query)"
fi

echo
echo "Restore complete. Verify with: make crawl-diagnosis"
