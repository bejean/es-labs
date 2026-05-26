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

## 2. Reinstall the `crawler-*` templates

### 2.1 Install — `make crawler-setup`

```bash
make crawler-setup
```

Equivalent shell (what the target runs against ES):

```bash
# 1. Component templates (4)
for f in elasticsearch/components/crawler-*.json; do
  name=$(basename "$f" .json)
  curl -sS $ES_AUTH -X PUT "$ES_URL/_component_template/$name" \
       -H 'Content-Type: application/json' -d @"$f"
done

# 2. Index templates (3)
curl -sS $ES_AUTH -X PUT "$ES_URL/_index_template/crawler-minimal" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/index-templates/es-crawler-template-minimal.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_index_template/crawler-ner" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/index-templates/es-crawler-template-ner.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_index_template/crawler-semantic" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/index-templates/es-crawler-template-semantic.json

# 3. Ingest pipeline NER
curl -sS $ES_AUTH -X PUT "$ES_URL/_ingest/pipeline/crawler-ner" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/pipelines/crawler-ner.json
```

### 2.2 Check — `make crawler-status`

```bash
make crawler-status
```

Equivalent shell:

```bash
curl -sS $ES_AUTH -X POST "$ES_URL/_index_template/_simulate_index/crawler-foo"
curl -sS $ES_AUTH -X POST "$ES_URL/_index_template/_simulate_index/crawler_ner-foo"
curl -sS $ES_AUTH -X POST "$ES_URL/_index_template/_simulate_index/crawler_semantic-foo"
curl -sS $ES_AUTH "$ES_URL/_index_template/crawler-*"
```

## 3. Reinstall the `blog-*` artefacts (semantic_search prototype)

### 3.1 Install — `make blog-setup-templates`

```bash
make blog-setup-templates
```

Equivalent shell (what the target runs against ES):

```bash
# 1. Component templates (4)
for f in blog-settings blog-mappings-common blog-mappings-en blog-mappings-fr; do
  curl -sS $ES_AUTH -X PUT "$ES_URL/_component_template/$f" \
       -H 'Content-Type: application/json' \
       -d @elasticsearch/components/${f}.json
done

# 2. Index templates (2)
curl -sS $ES_AUTH -X PUT "$ES_URL/_index_template/blog-en-template" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/index-templates/blog-en-template.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_index_template/blog-fr-template" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/index-templates/blog-fr-template.json

# 3. Inference endpoints (downloads native models on first PUT — 5–15 min)
curl -sS $ES_AUTH -X PUT "$ES_URL/_inference/sparse_embedding/elser-en" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/elser-en.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_inference/text_embedding/e5-multi" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/e5-multi.json
curl -sS $ES_AUTH -X PUT "$ES_URL/_inference/rerank/rerank-en" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/inference-endpoints/rerank-en.json

# 4. Ingest pipeline rerank-text (default_pipeline → derives rerank_text at index time)
curl -sS $ES_AUTH -X PUT "$ES_URL/_ingest/pipeline/rerank-text" \
     -H 'Content-Type: application/json' \
     -d @elasticsearch/pipelines/rerank-text.json
```

### 3.2 FR reranker (optional, via Eland) — `make blog-setup-rerank-fr`

```bash
make blog-setup-rerank-fr   # ~5–10 min: Eland pulls BAAI/bge-reranker-v2-m3 from HF
```

Skip if you do not need the French reranker.

### 3.3 Check — `make blog-status`

```bash
make blog-status
```

Equivalent shell:

```bash
curl -sS $ES_AUTH "$ES_URL/_cat/indices/blog-*?v"
curl -sS $ES_AUTH "$ES_URL/_cat/ml/trained_models?v&h=id,state,description"
curl -sS $ES_AUTH "$ES_URL/_inference/_all?pretty"
```

## 4. Re-index the legacy crawler corpus

```bash
make index \
    INPUT=data/output-clean/elastic-search-labs-blog-en \
    INDEX=elastic-search-labs-blog-en
```

## 5. Re-index the blog corpus (EN + FR)

```bash
make index INPUT=<dir-EN> INDEX=blog-en
make index INPUT=<dir-FR> INDEX=blog-fr
```

Each source directory holds documents of a single language, so they are indexed
directly into the already-typed `blog-en` / `blog-fr` indices — no ingest
pipeline and no language detection. The `body_semantic` (`semantic_text`) field
triggers ELSER / E5 embedding generation automatically at index time.

Verify:

```bash
curl -sS $ES_AUTH "$ES_URL/_cat/indices/blog-*?v"
```

End-to-end smoke test (if `make up-dev-search` is up):

```bash
curl -sS -X POST http://localhost:8001/api/search \
     -H 'Content-Type: application/json' \
     -d '{"query":"vector quantization","mode":"hybrid","lang":"auto","size":3}'
```

`mode` ∈ {`bm25`, `bm25_rerank`, `semantic`, `hybrid`}, `lang` ∈ {`auto`, `en`, `fr`}.

## 6. (Optional) Re-create the Kibana data view

Kibana stores its data views inside `kibana-data`, which the wipe destroyed.
Re-create them through the Kibana UI, or with the snippet below:

```bash
curl -X POST "http://localhost:5601/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "title": "crawler-elastic-search-labs-blog",
      "name": "crawler-elastic-search-labs-blog",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
  curl -X POST "http://localhost:5601/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "title": "elastic-search-labs-blog-en",
      "name": "elastic-search-labs-blog-en",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
  curl -X POST "http://localhost:5601/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "title": "elastic-search-labs-blog-fr",
      "name": "elastic-search-labs-blog-fr",
      "timeFieldName": "publication_date"
    }
  }' \
  -k -u elastic:elastic
  
```
