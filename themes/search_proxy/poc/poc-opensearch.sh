#!/usr/bin/env bash
# POC lot 1 — OpenSearch 3.10 natif (cf. docs/specs-search-multi-backend.md §5).
# Prérequis : tei-embed (8090), tei-rerank (8091), OpenSearch sans plugin sécurité (dev).
source "$(dirname "$0")/lib.sh"
O="${OPENSEARCH_URL:-http://host.docker.internal:9201}"
IDX=crawl-fr-poc

# Supprime (undeploy + delete) les modèles et connecteurs portant ce nom : idempotence.
cleanup_model() {
  curl -s "$O/_plugins/_ml/models/_search" -H "$H" -d "{\"query\":{\"term\":{\"name.keyword\":\"$1\"}},\"size\":50}" \
  | python3 -c "import json,sys; [print(h['_id'], h['_source'].get('connector_id','')) for h in json.load(sys.stdin).get('hits',{}).get('hits',[])]" \
  | while read -r mid cid; do
      curl -s -XPOST "$O/_plugins/_ml/models/$mid/_undeploy" >/dev/null
      curl -s -XDELETE "$O/_plugins/_ml/models/$mid" >/dev/null
      [ -n "$cid" ] && curl -s -XDELETE "$O/_plugins/_ml/connectors/$cid" >/dev/null
    done
}
# Crée connecteur + modèle distant déployé ; affiche le model_id.
register() { # register <nom> <fichier connecteur> [model_config json]
  local cid; cid=$(sed "s#infer-host#$INFER_HOST#" "$ROOT/opensearch/connectors/$2" \
    | curl -s -XPOST "$O/_plugins/_ml/connectors/_create" -H "$H" --data-binary @- \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['connector_id'])")
  curl -s -XPOST "$O/_plugins/_ml/models/_register?deploy=true" -H "$H" \
    -d "{\"name\":\"$1\",\"function_name\":\"remote\",\"connector_id\":\"$cid\"${3:+,\"model_config\":$3}}" \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['model_id'])"
}

step "0. Réglages ml-commons (connecteurs vers TEI en IP privée, http)"
curl -s -XPUT "$O/_cluster/settings" -H "$H" -d "{\"persistent\":{
  \"plugins.ml_commons.only_run_on_ml_node\":false,
  \"plugins.ml_commons.connector.private_ip_enabled\":true,
  \"plugins.ml_commons.trusted_connector_endpoints_regex\":[\"^http://$INFER_HOST:809[01]/.*\$\"]}}" \
  | check "cluster settings" "d['acknowledged']"

step "1. Modèle distant bge-m3 (connecteur -> TEI /v1/embeddings)"
cleanup_model poc-bge-m3
EMB=$(register poc-bge-m3 bge-m3-embedding.json \
  '{"model_type":"text_embedding","embedding_dimension":1024,"framework_type":"sentence_transformers","additional_config":{"space_type":"cosinesimil"}}')
sleep 3
curl -s -XPOST "$O/_plugins/_ml/models/$EMB/_predict" -H "$H" -d '{"parameters":{"input":["bonjour"]}}' \
  | check "predict = 1024 dims" "len(d['inference_results'][0]['output'][0]['data'])==1024"

step "2. Champ semantic + chunking natif (delimiter puis fixed_token_length)"
curl -s -XDELETE "$O/$IDX" >/dev/null
curl -s -XPUT "$O/$IDX" -H "$H" -d "{\"settings\":{\"index\":{\"knn\":true}},\"mappings\":{\"properties\":{
  \"title\":{\"type\":\"text\"},\"url\":{\"type\":\"keyword\"},\"lang\":{\"type\":\"keyword\"},
  \"body\":{\"type\":\"semantic\",\"model_id\":\"$EMB\",\"raw_field_type\":\"text\",\"chunking\":[
    {\"algorithm\":\"delimiter\",\"parameters\":{\"delimiter\":\"\\n\\n\"}},
    {\"algorithm\":\"fixed_token_length\",\"parameters\":{\"token_limit\":128,\"overlap_rate\":0.2}}]}}}}" \
  | check "création index" "d['acknowledged']"
curl -s -XPOST "$O/$IDX/_bulk?refresh=true" -H 'Content-Type: application/x-ndjson' --data-binary $'{"index":{"_id":"d1"}}\n{"lang":"fr","title":"Recherche vectorielle","url":"https://ex/1","body":"La recherche vectorielle compare des embeddings denses pour trouver des documents proches par le sens."}\n{"index":{"_id":"d2"}}\n{"lang":"fr","title":"Recette de la tarte aux pommes","url":"https://ex/2","body":"Étaler la pâte, disposer les pommes en lamelles et cuire 35 minutes à 180 degrés."}\n{"index":{"_id":"p3"}}\n{"lang":"fr","title":"Guide long","url":"https://ex/3","body":"Première partie : installation et configuration du schéma.\\n\\nDeuxième partie : la recherche hybride fusionne BM25 et vecteurs par RRF."}\n' \
  | check "bulk sans erreur" "not d['errors']"
curl -s "$O/$IDX/_doc/p3" | check "p3 découpé en 2 chunks de 1024 dims" \
  "[len(c['embedding']) for c in d['_source']['body_semantic_info']['chunks']]==[1024,1024]"

step "3. Requête neural native"
curl -s "$O/$IDX/_search" -H "$H" -d '{"query":{"neural":{"body":{"query_text":"trouver des textes similaires par le sens"}}}}' \
  | check "d1 en tête" "d['hits']['hits'][0]['_id']=='d1'"

step "4. Hybride RRF natif (hybrid + score-ranker-processor)"
curl -s -XPUT "$O/_search/pipeline/hybrid-rrf" -H "$H" \
  -d '{"phase_results_processors":[{"score-ranker-processor":{"combination":{"technique":"rrf","rank_constant":60}}}]}' >/dev/null
curl -s "$O/$IDX/_search?search_pipeline=hybrid-rrf" -H "$H" -d '{"query":{"hybrid":{"queries":[
  {"multi_match":{"query":"recherche vectorielle","fields":["title^3","body"]}},
  {"neural":{"body":{"query_text":"recherche vectorielle"}}}]}}}' \
  | check "d1 en tête, score RRF 2/61" "d['hits']['hits'][0]['_id']=='d1' and abs(d['hits']['hits'][0]['_score']-2/61)<1e-4"

step "5. Rerank natif (processeur rerank ml_opensearch -> connecteur TEI /rerank)"
cleanup_model poc-bge-reranker-v2-m3
RR=$(register poc-bge-reranker-v2-m3 bge-reranker-v2-m3.json)
sleep 3
curl -s -XPUT "$O/_search/pipeline/rerank-tei" -H "$H" \
  -d "{\"response_processors\":[{\"rerank\":{\"ml_opensearch\":{\"model_id\":\"$RR\"},\"context\":{\"document_fields\":[\"title\",\"body\"]}}}]}" >/dev/null
curl -s "$O/$IDX/_search?search_pipeline=rerank-tei" -H "$H" -d '{"query":{"multi_match":{"query":"pommes recherche","fields":["title","body"]}},
  "ext":{"rerank":{"query_context":{"query_text":"comment cuisiner un dessert aux fruits"}}}}' \
  | check "d2 (recette) remonte en tête" "d['hits']['hits'][0]['_id']=='d2'"

summary
