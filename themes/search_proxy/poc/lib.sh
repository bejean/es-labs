# Helpers communs aux POC search_proxy (lot 1). Sourcé, pas exécuté.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
# Nom sous lequel les MOTEURS joignent TEI (pas ce script) : infer-host sur
# labs-net (dns-infer), host.docker.internal sinon.
INFER_HOST="${INFER_HOST:-infer-host}"
TEI_EMBED_URL="${TEI_EMBED_URL:-http://host.docker.internal:8090}"   # vu depuis ce script
H='Content-Type: application/json'
# Compteurs dans un fichier : `check` tourne souvent en fin de pipe (sous-shell).
RESULTS="$(mktemp)"; trap 'rm -f "$RESULTS"' EXIT
ok()   { echo "  PASS  $*"; echo P >> "$RESULTS"; }
ko()   { echo "  FAIL  $*"; echo F >> "$RESULTS"; }
step() { echo; echo "== $*"; }
check() { # check "<label>" "<python expr sur d>" <<< json
  local label="$1" expr="$2" out
  if out=$(python3 -c "import json,sys; d=json.load(sys.stdin); r=($expr); print(r); sys.exit(0 if r not in (False,None,0,'',[]) else 1)" 2>&1); then
    ok "$label -> $out"; else ko "$label -> $out"; fi
}
summary() {
  local p f; p=$(grep -c P "$RESULTS" || true); f=$(grep -c F "$RESULTS" || true)
  echo; echo "Résultat : $p PASS, $f FAIL"; [ "$f" -eq 0 ]
}
