#!/usr/bin/env bash
# POC lot 1 — Solr 10.1 natif (cf. docs/specs-search-multi-backend.md §5).
# Prérequis : tei-embed (8090) et Solr (core `crawl`, configset solr/configsets/search-proxy).
source "$(dirname "$0")/lib.sh"
S="${SOLR_URL:-http://host.docker.internal:8983/solr/crawl}"

step "1. Modèle bge-m3 (OpenAiEmbeddingModel -> TEI) dans le model store"
curl -s -XDELETE "$S/schema/text-to-vector-model-store/bge-m3" >/dev/null || true
sed "s#infer-host#$INFER_HOST#" "$ROOT/solr/models/bge-m3.json" \
  | curl -s -XPUT "$S/schema/text-to-vector-model-store" -H "$H" --data-binary @- \
  | check "PUT model store" "d['responseHeader']['status']==0"

step "2. Vectorisation native à l'indexation (chaîne textToVector)"
curl -s -XPOST "$S/update?commit=true" -H "$H" -d '{"delete":{"query":"*:*"}}' >/dev/null
curl -s -XPOST "$S/update?update.chain=textToVector&commit=true" -H "$H" -d '[
 {"id":"d1","lang":"fr","title":"Recherche vectorielle","url":"https://ex/1","body":"La recherche vectorielle compare des embeddings denses pour trouver des documents proches par le sens."},
 {"id":"d2","lang":"fr","title":"Recette de la tarte aux pommes","url":"https://ex/2","body":"Étaler la pâte, disposer les pommes en lamelles et cuire 35 minutes à 180 degrés."}]' \
  | check "indexation" "d['responseHeader']['status']==0"
curl -s "$S/select?q=id:d1&fl=body_vector" | check "body_vector = 1024 dims" "len(d['response']['docs'][0]['body_vector'])==1024"

step "3. Requête texte -> vecteur native (knn_text_to_vector)"
curl -s "$S/select" --data-urlencode 'q={!knn_text_to_vector model=bge-m3 f=body_vector topK=2}trouver des textes similaires par le sens' \
  --data-urlencode 'fl=id,score' | check "d1 en tête" "d['response']['docs'][0]['id']=='d1'"

step "4. Chunks enfants vectorisés par la chaîne native (attendu : NON supporté)"
curl -s -XPOST "$S/update?update.chain=textToVector&commit=true" -H "$H" -d '[
 {"id":"p3","title":"Guide long","body":"Un guide.","chunks":[{"id":"p3-c0","chunk_text":"Première partie : installation."}]}]' >/dev/null
curl -s "$S/select?q=id:p3-c0&fl=chunk_vector" \
  | python3 -c "import json,sys; d=json.load(sys.stdin)['response']['docs'][0]; print('  INFO  enfant vectorisé nativement :', 'oui' if d.get('chunk_vector') else 'non (fallback applicatif requis)')"

step "5. Chunks vectorisés côté application + requête native (best-child)"
python3 - "$TEI_EMBED_URL" <<'PY' | curl -s -XPOST "$S/update?commit=true" -H "$H" --data-binary @- | check "indexation chunks" "d['responseHeader']['status']==0"
import json, sys, urllib.request
chunks = ["Première partie : installation de Solr et configuration du schéma.",
          "Deuxième partie : la recherche hybride fusionne BM25 et vecteurs par RRF."]
req = urllib.request.Request(sys.argv[1] + "/v1/embeddings",
      json.dumps({"input": chunks, "model": "BAAI/bge-m3"}).encode(), {"Content-Type": "application/json"})
vec = [x["embedding"] for x in json.load(urllib.request.urlopen(req))["data"]]
print(json.dumps([{"id": "p5", "title": "Guide long", "body": "Un guide en plusieurs parties.",
  "chunks": [{"id": f"p5-c{i}", "chunk_text": t, "chunk_vector": v} for i, (t, v) in enumerate(zip(chunks, vec))]}]))
PY
curl -s "$S/select" --data-urlencode 'q={!parent which=$allParents score=max v=$cq}' \
  --data-urlencode 'allParents=*:* -_nest_path_:*' \
  --data-urlencode 'cq={!knn_text_to_vector model=bge-m3 f=chunk_vector topK=5 childrenOf=$allParents}comment fusionner lexical et sémantique' \
  --data-urlencode 'fl=id,score,chunks,[child fl=id childFilter=$cq limit=1]' \
  | check "meilleur chunk = p5-c1" "d['response']['docs'][0]['chunks'][0]['id']=='p5-c1'"

step "6. Hybride RRF natif (CombinedQuerySearchHandler /hybrid)"
# NB Solr 10.1 : avec fields=["id","score"] seuls, `score` est celui d'une
# sous-requête et non le score RRF (maxScore correct) -> demander un champ stocké.
curl -s "$S/hybrid" -H "$H" -d '{
 "queries":{"lexical":{"edismax":{"query":"recherche vectorielle","qf":"title^3 body"}},
            "vector":{"knn_text_to_vector":{"model":"bge-m3","f":"body_vector","topK":10,"query":"recherche vectorielle"}}},
 "limit":5,"fields":["id","title","score"],
 "params":{"combiner":true,"combiner.query":["lexical","vector"],"combiner.algorithm":"rrf","combiner.rrf.k":"60"}}' \
  | check "d1 en tête, score RRF 2/61" "d['response']['docs'][0]['id']=='d1' and abs(d['response']['docs'][0]['score']-2/61)<1e-4"

echo; echo "  INFO  Rerank cross-encoder : pas d'équivalent natif Solr (LTR / late-interaction seulement) -> fallback TEI /rerank."
summary
