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
export ES_URL=http://localhost:9200
export ES_AUTH="-uelastic:elastic"   # adjust to your $ES_PASSWORD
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
curl -sS $ES_AUTH "$ES_URL/_license" | jq '.license | {status,type,expiry_date}'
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
make crawl-setup-semantic    # + semantic mappings/templates + rerank-text pipeline + inference endpoints
make crawl-setup-rerank-fr   # optional FR reranker — ~5–10 min: Eland pulls BAAI/bge-reranker-v2-m3 from HF
```

Equivalent shell for the semantic stack (what the target runs against ES):

```bash
# 1. Base + semantic component templates
for f in crawler-settings crawler-mappings-en crawler-mappings-fr \
         crawler-mappings-semantic-en crawler-mappings-semantic-fr; do
  curl -sS $ES_AUTH -X PUT "$ES_URL/_component_template/$f" \
       -H 'Content-Type: application/json' -d @elasticsearch/components/${f}.json
done

# 2. Index templates
curl -sS $ES_AUTH -X PUT "$ES_URL/_index_template/crawl-en-semantic-template" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/index-templates/crawl-en-semantic-template.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_index_template/crawl-fr-semantic-template" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/index-templates/crawl-fr-semantic-template.json

# 3. Ingest pipeline rerank-text (default_pipeline → derives rerank_text at index time)
curl -sS $ES_AUTH -X PUT "$ES_URL/_ingest/pipeline/rerank-text" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/pipelines/rerank-text.json

# 4. Inference endpoints (downloads native models on first PUT — 5–15 min)
curl -sS $ES_AUTH -X PUT "$ES_URL/_inference/sparse_embedding/elser-en" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/elser-en.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_inference/text_embedding/e5-multi" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/e5-multi.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_inference/rerank/rerank-en" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/rerank-en.json
```

### 2.2 Check — `make crawl-status`

```bash
make crawl-status
```

Equivalent shell (simulate the 6 mutually-exclusive patterns + list templates):

```bash
for p in crawl-en crawl-fr crawl-ner-en crawl-ner-fr crawl-semantic-en crawl-semantic-fr; do
  curl -sS $ES_AUTH -X POST "$ES_URL/_index_template/_simulate_index/x-$p"
done
curl -sS $ES_AUTH "$ES_URL/_index_template/crawl-*"
curl -sS $ES_AUTH "$ES_URL/_cat/ml/trained_models?v&h=id,state,description"
curl -sS $ES_AUTH "$ES_URL/_inference/_all?pretty"
```

## 3. Re-index the corpus (EN + FR)

Each source directory holds documents of a single language, so they are indexed
directly into the typed target index following the naming convention
(`*-crawl-{en,fr}` minimal, `*-crawl-ner-{en,fr}`, `*-crawl-semantic-{en,fr}`):

```bash
make index INPUT=<dir-EN> INDEX=elastic-search-labs-crawl-semantic-en
make index INPUT=<dir-FR> INDEX=elastic-search-labs-crawl-semantic-fr
```

For the semantic indices, the `body_semantic` (`semantic_text`) field triggers
ELSER / E5 embedding generation automatically at index time, and the
`rerank-text` default_pipeline derives `rerank_text`. For the NER feature
(`*-crawl-ner-{en,fr}`), the `crawler-ner` default_pipeline fills `tags.*` (the
NER trained model must be deployed).

Verify:

```bash
curl -sS $ES_AUTH "$ES_URL/_cat/indices/*-crawl-*?v"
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
      "title": "*-crawl-*",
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
      "title": "elastic-search-labs-crawl-semantic-en",
      "name": "elastic-search-labs-crawl-semantic-en",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
  curl -X POST "http://localhost:5601/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "title": "elastic-search-labs-crawl-semantic-fr",
      "name": "elastic-search-labs-crawl-semantic-fr",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
```
