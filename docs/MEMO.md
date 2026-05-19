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
ES_URL=http://localhost:9200
ES_AUTH="-u elastic:elastic"   # adjust to your $ES_PASSWORD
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

## 2. Reinstall the `crawler-*` templates (legacy workflow)

Component templates first — they must be uploaded **before** any index template
that references them.

```bash
for f in elasticsearch/components/*.json; do
  name=$(basename "$f" .json)
  curl -sS -X PUT "$ES_URL/_component_template/$name" $ES_AUTH \
       -H "Content-Type: application/json" -d @"$f"
done
```

Index templates:

```bash
curl -sS -X PUT "$ES_URL/_index_template/crawler-minimal"  $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/index-templates/es-crawler-template-minimal.json

curl -sS -X PUT "$ES_URL/_index_template/crawler-ner"      $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/index-templates/es-crawler-template-ner.json

curl -sS -X PUT "$ES_URL/_index_template/crawler-semantic" $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/index-templates/es-crawler-template-semantic.json
```

Ingest pipeline NER:

```bash
curl -sS -X PUT "$ES_URL/_ingest/pipeline/crawler-ner" $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/pipelines/crawler-ner.json
```

Quick check:

```bash
curl -sS $ES_AUTH "$ES_URL/_index_template/crawler-*" | jq '.index_templates[].name'
```

These `crawler-*` artefacts are not required by the blog prototype — re-apply
them only if you need the legacy workflow.

## 3. Reinstall the `blog-*` artefacts (semantic_search prototype)

```bash
make blog-setup-templates    # components + index templates + inference endpoints + lang_ident_model_1 + blog-router pipeline
make blog-setup-rerank-fr    # Eland: BAAI/bge-reranker-v2-m3 (~2.3 GB from HF) + rerank-fr endpoint
```

Notes:

- `blog-setup-templates` is **blocking** on `PUT _inference/...` until each
  native model (`.elser_model_2`, `.multilingual-e5-small`, `.rerank-v1`) is
  downloaded and ready — count 5–15 min depending on bandwidth.
- `blog-setup-rerank-fr` pulls `BAAI/bge-reranker-v2-m3` from Hugging Face via
  Eland — needs Internet access and is the slowest step (~5–10 min). Skip it if
  you do not need the FR reranker.

Verify:

```bash
make blog-status
```

## 4. Re-index the legacy crawler corpus

```bash
make index \
    INPUT=data/output.save/elastic-search-labs-blog/clean \
    INDEX=crawler-elastic-search-labs-blog
```

## 5. Re-index the blog corpus (EN + FR)

```bash
make blog-index        # = blog-index-en + blog-index-fr
```

The two corpora are sent to the virtual `blog-bootstrap` index; the
`blog-router` ingest pipeline runs `lang_ident_model_1` and re-routes documents
to `blog-en` or `blog-fr` automatically. Non EN/FR documents are dropped.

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
```
