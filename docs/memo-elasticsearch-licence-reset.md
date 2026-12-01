# Memo — periodic reset of the 30-day trial license

The Elasticsearch cluster runs under an auto-generated **trial license** that
expires after 30 days (`xpack.license.self_generated.type=trial` in
`docker-compose.yml`). To renew it — or to start fresh after an `ES_VERSION`
bump — we wipe **only** the `es-data` and `kibana-data` volumes, restart, then
reinstall templates, pipelines, inference endpoints and re-index the corpora.
The model caches (`hf-cache`, `flair-cache`, `spacy-cache`) are **preserved** to
avoid re-downloading several GB of HF / Flair / SpaCy models.

The trial license is created automatically by Elasticsearch on first start when
the data directory is empty — no manual `POST _license/start_trial` is needed.

## 0. Pre-requisites

```bash
export ES_HOST=http://localhost:9200
export ES_PASSWORD=elastic   # doit correspondre au ES_PASSWORD de votre .env
```

- Stack already configured: `.env` with `PROJECT_NAME`, `ES_VERSION`,
  `ES_PASSWORD` defined.
- Model-cache volumes (`hf-cache`, `flair-cache`, `spacy-cache`) are preserved
  by the procedure below — saves ~10–20 min of model re-downloads.

## 1. Wipe `es-data` + `kibana-data` (renews the trial)

```bash
make stack-reset-elastic       # answer "yes"
```

Manual equivalent (only if you want to drive each step yourself):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml \
    stop elasticsearch kibana kibana_settings
docker compose -f docker-compose.yml -f docker-compose.dev.yml \
    rm -f elasticsearch kibana kibana_settings
docker volume rm eslabs-es-data eslabs-kibana-data
docker compose -f docker-compose.yml -f docker-compose.dev.yml \
    up -d elasticsearch kibana
```

Verify the license restarted for ~30 days and the model caches are still here:

```bash
curl -sS -u elastic:$ES_PASSWORD "$ES_HOST/_license" | jq '.license | {status,type,expiry_date}'
docker volume ls | grep eslabs-                  # hf-cache / flair-cache / spacy-cache still present
```

## 2. Reinstall the crawler stacks

The artefacts are organised as **source (crawl) → feature → index target** per
language. Install the feature stack(s) you need — each is idempotent and
re-installs the base components it depends on.

### 2.1 Install — `make crawl-setup-{minimal,ner,semantic}`

```bash
make crawl-setup-minimal     # base components + crawl-{en,fr} templates
make crawl-setup-ner         # + NER mapping/templates + crawler-ner pipeline
make crawl-setup-semantic    # + semantic mappings/templates (e5/ELSER) + rerank-text pipeline + inference endpoints
make crawl-setup-rerank      # rerank-fr / rerank-en — (re)creates the hugging_face endpoints → tei-rerank:8091 (bge-reranker-v2-m3). Requires tei-rerank up.
make crawl-setup-bge-m3      # external dense BGE-M3 — (re)creates the openai endpoint → tei-embed:8090, then installs the m3 templates (powers crawl-semantic-m3-{en,fr}-*). Requires the embedding service up.
```

Equivalent shell for the semantic stack (what the target runs against Elasticsearch):

```bash
# 1. Base + semantic component templates (e5/ELSER)
for f in crawler-settings crawler-mappings-en crawler-mappings-fr \
         crawler-mappings-semantic-en crawler-mappings-semantic-fr; do
  curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_component_template/$f" \
       -H 'Content-Type: application/json' -d @elasticsearch/components/${f}.json
done

# 2. Index templates (e5/ELSER patterns crawl-semantic-{en,fr}-*)
for t in crawl-en-semantic-template crawl-fr-semantic-template; do
  curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_index_template/$t" \
       -H 'Content-Type: application/json' \
       -d @elasticsearch/index-templates/${t}.json
done

# 3. Ingest pipeline rerank-text (default_pipeline → derives rerank_text at index time)
curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_ingest/pipeline/rerank-text" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/pipelines/rerank-text.json

# 4. Inference endpoints (downloads native models on first PUT — 5–15 min)
curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_inference/sparse_embedding/elser-en" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/elser-en.json
curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_inference/text_embedding/e5-multi" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/e5-multi.json
# rerank-en / rerank-fr: external hugging_face → tei-rerank, see `make crawl-setup-rerank`

# 5. External dense BGE-M3 endpoint — service "openai" pointing at the dedicated
#    TEI embedding server tei-embed (llamacpp stack, :8090). No Eland import, no ML node.
#    The embedding service must be up and healthy first:
#      make -C llamacpp llamacpp-up && make -C llamacpp embed-check   # expects: dims = 1024
#    Elasticsearch reaches it via host.docker.internal (extra_hosts on the elasticsearch
#    service). Prefer `make crawl-setup-bge-m3`, which asserts 1024 dims, removes
#    any old internal Eland backend, then PUTs the openai endpoint:
curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_inference/text_embedding/bge-m3" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/bge-m3.json

# 6. BGE-M3 m3 templates — installed HERE, after the endpoint: their explicit
#    bbq_hnsw index_options only validate once bge-m3's model_settings exist.
for f in crawler-mappings-semantic-m3-en crawler-mappings-semantic-m3-fr; do
  curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_component_template/$f" \
       -H 'Content-Type: application/json' -d @elasticsearch/components/${f}.json
done
for t in crawl-en-semantic-m3-template crawl-fr-semantic-m3-template; do
  curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_index_template/$t" \
       -H 'Content-Type: application/json' \
       -d @elasticsearch/index-templates/${t}.json
done
```

> **`e5-multi` à `num_threads=2`** (rebudget ML : proc. ML). `num_threads`
> n'est **pas** modifiable in-place : pour le changer il faut
> `DELETE /_inference/text_embedding/<id>?force=true` puis re-PUT (cf. `make crawl-reset-inference`).
> `bge-m3` est désormais **externe** (openai → tei-embed) : aucun `num_threads`, aucun modèle Eland.

### 2.2 Check — `make crawl-status`

```bash
make crawl-status
```

Equivalent shell (simulate the 8 mutually-exclusive patterns + list templates):

```bash
for p in crawl-en crawl-fr crawl-ner-en crawl-ner-fr crawl-semantic-en crawl-semantic-fr \
         crawl-semantic-m3-en crawl-semantic-m3-fr; do
  curl -sS -u elastic:$ES_PASSWORD -X POST "$ES_HOST/_index_template/_simulate_index/$p-x"
done
curl -sS -u elastic:$ES_PASSWORD "$ES_HOST/_index_template/crawl-*"
curl -sS -u elastic:$ES_PASSWORD "$ES_HOST/_cat/ml/trained_models?v&h=id,state,description"
curl -sS -u elastic:$ES_PASSWORD "$ES_HOST/_inference/_all?pretty"
```

## 3. Re-index the corpus (EN + FR)

Each source directory holds documents of a single language, so they are indexed
directly into the typed target index following the naming convention
(`crawl-{en,fr}-*` minimal, `crawl-ner-{en,fr}-*`, `crawl-semantic-{en,fr}-*` for
e5/ELSER, `crawl-semantic-m3-{en,fr}-*` for BGE-M3):

```bash
make index INPUT=<dir-EN> INDEX=crawl-semantic-en-elastic-search-labs
make index INPUT=<dir-FR> INDEX=crawl-semantic-fr-elastic-search-labs
# BGE-M3 dense variant (requires `make crawl-setup-bge-m3` first):
make index INPUT=<dir-EN> INDEX=crawl-semantic-m3-en-elastic-search-labs
make index INPUT=<dir-FR> INDEX=crawl-semantic-m3-fr-elastic-search-labs
```

For the semantic indices, the `body_semantic` (`semantic_text`) field triggers
ELSER / E5 / BGE-M3 embedding generation automatically at index time (the model is
selected by the index-name pattern via its template), and the
`rerank-text` default_pipeline derives `rerank_text`. For the NER feature
(`crawl-ner-{en,fr}-*`), the `crawler-ner` default_pipeline fills `tags.*` (the
NER trained model must be deployed).

Verify:

```bash
curl -sS -u elastic:$ES_PASSWORD "$ES_HOST/_cat/indices/crawl-*?v"
```

End-to-end smoke test (if `make up-dev-search` is up):

```bash
curl -sS -X POST http://localhost:8001/api/search \
     -H 'Content-Type: application/json' \
     -d '{"query":"vector quantization","mode":"hybrid","lang":"auto","size":3}'
```

`mode` ∈ {`bm25`, `bm25_rerank`, `semantic`, `hybrid`}, `lang` ∈ {`auto`, `en`, `fr`}.

## 4. (Optional) Re-create the Kibana data view

Kibana stores its data views inside `kibana-data`, which the wipe destroyed.
Re-create them through the Kibana UI, or with the snippet below:

```bash
curl -X POST "http://localhost:5601/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "title": "crawl-*",
      "name": "all crawl indices",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
  curl -X POST "http://localhost:5601/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "title": "crawl-semantic-en-elastic-search-labs",
      "name": "crawl-semantic-en-elastic-search-labs",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
  curl -X POST "http://localhost:5601/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "title": "crawl-semantic-fr-elastic-search-labs",
      "name": "crawl-semantic-fr-elastic-search-labs",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
```

## Annexe — Tester le service d'embedding externe (bge-m3)

1. **Health** du service :

```bash
curl -s http://localhost:8090/health
```

2. **Embedding simple** (renvoie le JSON OpenAI-compatible) :

```bash
curl -s http://localhost:8090/v1/embeddings \
  -H "Content-Type: application/json" \
  -d '{"input":"contrat à durée déterminée","model":"bge-m3"}'
```

3. **Assert dimension == 1024** (équivalent de `make embed-check` côté `llamacpp/`) :

```bash
curl -s http://localhost:8090/v1/embeddings \
  -H "Content-Type: application/json" \
  -d '{"input":"contrat à durée déterminée","model":"bge-m3"}' \
  | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data'][0]['embedding']))"
```

4. **Batch multi-entrées** (compte vecteurs + dims) :

```bash
curl -s http://localhost:8090/v1/embeddings \
  -H "Content-Type: application/json" \
  -d '{"input":["première phrase","seconde phrase"],"model":"bge-m3"}' \
  | python3 -c "import sys,json;d=json.load(sys.stdin)['data'];print(len(d),'vecteurs,',len(d[0]['embedding']),'dims')"
```

**Notes :**

- Depuis **l'hôte** : `localhost:8090`. Depuis le **conteneur Elasticsearch** (ce que fait
  l'endpoint `bge-m3`) : `http://host.docker.internal:8090/v1/embeddings`.
- `"model":"bge-m3"` = l'`--alias` (`EMBED_MODEL_ALIAS`) ; llama.cpp l'ignore
  pour le routage (un seul modèle chargé).
- Raccourci équivalent : `cd llamacpp && make embed-check` (affiche `dims = 1024`).

### Via le endpoint Elasticsearch (`_inference`)

Maillon suivant : vérifier qu'**Elasticsearch** sait appeler le service externe
via son endpoint d'inférence `bge-m3` (`text_embedding`, service `openai` →
`host.docker.internal:8090`).

1. **Vérifier que l'endpoint existe / sa config** :

```bash
curl -sS -u elastic:$ES_PASSWORD "$ES_HOST/_inference/bge-m3?pretty"
```

2. **Calculer un embedding via Elasticsearch** (Elasticsearch relaie vers le service externe) :

```bash
curl -sS -u elastic:$ES_PASSWORD -X POST \
  "$ES_HOST/_inference/text_embedding/bge-m3" \
  -H 'Content-Type: application/json' \
  -d '{"input":"contrat à durée déterminée"}'
```

3. **Assert dimension == 1024** (note : le vecteur est sous `text_embedding`, pas
   `data`, contrairement à l'API OpenAI directe) :

```bash
curl -sS -u elastic:$ES_PASSWORD -X POST \
  "$ES_HOST/_inference/text_embedding/bge-m3" \
  -H 'Content-Type: application/json' \
  -d '{"input":"contrat à durée déterminée"}' \
  | python3 -c "import sys,json;print(len(json.load(sys.stdin)['text_embedding'][0]['embedding']))"
```

4. **Batch multi-entrées** (compte vecteurs + dims) :

```bash
curl -sS -u elastic:$ES_PASSWORD -X POST \
  "$ES_HOST/_inference/text_embedding/bge-m3" \
  -H 'Content-Type: application/json' \
  -d '{"input":["première phrase","seconde phrase"]}' \
  | python3 -c "import sys,json;d=json.load(sys.stdin)['text_embedding'];print(len(d),'vecteurs,',len(d[0]['embedding']),'dims')"
```

**Notes :**

- Depuis l'hôte, exporter d'abord `ES_HOST=http://localhost:9200` et
  `ES_PASSWORD=…` (cf. `.env`). En Dev Tools Kibana, équivalent :
  `POST _inference/text_embedding/bge-m3` + `{ "input": "..." }`.
- Différence de chemin JSON : service direct → `data[i].embedding` ;
  endpoint Elasticsearch → `text_embedding[i].embedding`.
- Si ce test échoue alors que le volet « service direct » passe, le problème est
  côté wiring Elasticsearch (url `host.docker.internal:8090`, endpoint absent) et non côté
  llama.cpp. Endpoint (re)créé par `make crawl-setup-bge-m3`
  (`elasticsearch/inference-endpoints/bge-m3.json`).
