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
make crawl-setup-semantic    # + semantic mappings/templates (e5/ELSER + BGE-M3) + rerank-text pipeline + inference endpoints
make crawl-setup-rerank-fr   # optional FR reranker — ~5–10 min: Eland pulls BAAI/bge-reranker-v2-m3 from HF
make crawl-setup-bge-m3      # optional dense BGE-M3 — ~5–10 min: Eland pulls BAAI/bge-m3 from HF (powers crawl-semantic-m3-{en,fr}-*)
```

Equivalent shell for the semantic stack (what the target runs against ES):

```bash
# 1. Base + semantic component templates (e5/ELSER + BGE-M3)
for f in crawler-settings crawler-mappings-en crawler-mappings-fr \
         crawler-mappings-semantic-en crawler-mappings-semantic-fr \
         crawler-mappings-semantic-m3-en crawler-mappings-semantic-m3-fr; do
  curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_component_template/$f" \
       -H 'Content-Type: application/json' -d @elasticsearch/components/${f}.json
done

# 2. Index templates (e5/ELSER patterns + BGE-M3 patterns crawl-semantic-m3-{en,fr}-*)
for t in crawl-en-semantic-template crawl-fr-semantic-template \
         crawl-en-semantic-m3-template crawl-fr-semantic-m3-template; do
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
curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_inference/rerank/rerank-en" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/rerank-en.json

# 5. Dense BGE-M3 endpoint — requires the Eland import first (make crawl-setup-bge-m3),
#    which pulls BAAI/bge-m3 (task_type text_embedding, max-input 512) → trained model baai__bge-m3.
#    L'import Eland ne déploie pas le modèle : il faut démarrer le déploiement
#    (threads=2) avant le PUT de l'endpoint, sinon la validation post-création
#    échoue avec « must be deployed ».
curl -sS -u elastic:$ES_PASSWORD -X POST \
     "$ES_HOST/_ml/trained_models/baai__bge-m3/deployment/_start?number_of_allocations=1&threads_per_allocation=2&wait_for=started&timeout=10m"
curl -sS -u elastic:$ES_PASSWORD -X PUT "$ES_HOST/_inference/text_embedding/bge-m3" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/bge-m3.json
```

> **`e5-multi` / `bge-m3` à `num_threads=2`** (rebudget ML : 13/16 proc.). `num_threads`
> n'est **pas** modifiable in-place : pour le changer il faut
> `DELETE /_inference/text_embedding/<id>?force=true` puis re-PUT (cf. `make crawl-reset-inference`).
>
> Pour les modèles importés via Eland (**BGE-M3**, **reranker FR**), `num_threads` est
> porté par le **déploiement** (`deployment/_start?threads_per_allocation=N`), pas par
> l'endpoint. Pour le changer : `deployment/_stop?force=true` puis re-`_start` avec la
> nouvelle valeur (`make crawl-reset-inference` stoppe les deux déploiements). Un
> `_inference/_update` ne touche **pas** un déploiement démarré à la main.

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
