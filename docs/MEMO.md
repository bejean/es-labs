# Memo — install templates, index, and create the Kibana data view

End-to-end commands for the `elastic-search-labs-blog` workflow:
install ES templates → bulk-index → register the Kibana data view.

## Shared variables

```bash
ES_URL=http://localhost:9200
ES_AUTH="-u elastic:elastic"
```

## 1. Component templates

Must be uploaded **before** any index template that references them.

```bash
for f in elasticsearch/components/*.json; do
  name=$(basename "$f" .json)
  curl -sS -X PUT "$ES_URL/_component_template/$name" $ES_AUTH \
       -H "Content-Type: application/json" -d @"$f"
done
```

## 2. Index templates

```bash
curl -sS -X PUT "$ES_URL/_index_template/crawler-minimal"  $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/index-templates/es-crawler-template-minimal.json

curl -sS -X PUT "$ES_URL/_index_template/crawler-ner"      $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/index-templates/es-crawler-template-ner.json

curl -sS -X PUT "$ES_URL/_index_template/crawler-semantic" $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/index-templates/es-crawler-template-semantic.json
```

## 3. Ingest pipeline NER

```bash
curl -sS -X PUT "$ES_URL/_ingest/pipeline/crawler-ner" $ES_AUTH \
     -H "Content-Type: application/json" -d @elasticsearch/pipelines/crawler-ner.json
```

## 4. Index the crawled data

```bash
make index \
     INPUT=data/output.save/elastic-search-labs-blog/clean \
     INDEX=crawler-elastic-search-labs-blog
```

Equivalent de 
```bash
./scripts/elasticsearch_indexer.sh \
    --input data/output.save/elastic-search-labs-blog/clean \
    --index crawler-elastic-search-labs-blog \
    --host http://localhost:9200 \
    --user elastic \
    --password elastic
```

## 5. Create the Kibana data view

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

---

# Memo — blog search prototype (semantic_search family)

Bilingual EN/FR search demo over `elastic-search-labs-blog-{en,fr}`. Five steps
from a clean stack to a working UI.

## 1. Component + index templates + lang-router + inference endpoints

```bash
ES_URL=http://localhost:9200 ES_PASSWORD=elastic \
  bash elasticsearch/scripts/setup-blog-stack.sh
```

This installs in order:

- 4 component templates: `blog-settings`, `blog-mappings-common`, `blog-mappings-en`, `blog-mappings-fr`
- 2 index templates: `blog-en-template`, `blog-fr-template`
- 3 inference endpoints: `elser-en` (sparse), `e5-multi` (dense), `rerank-en` (rerank)
- starts the built-in `lang_ident_model_1`
- the `blog-router` ingest pipeline

## 2. Import FR reranker via Eland (optional but recommended)

```bash
make blog-setup-rerank-fr
```

Pulls `BAAI/bge-reranker-v2-m3` from Hugging Face, deploys it as the
trained model `baai__bge-reranker-v2-m3`, then creates the `rerank-fr` inference
endpoint pointing at it.

## 3. Index the corpus through the router

```bash
make blog-index   # = blog-index-en + blog-index-fr
```

The two corpora are sent to a virtual `blog-bootstrap` index; the
`blog-router` pipeline runs `lang_ident_model_1` and re-routes documents to
`blog-en` or `blog-fr` automatically. Non EN/FR docs are dropped.

## 4. Start search-api + search-ui

```bash
make up-dev-search
# search-api  : http://localhost:8001/docs
# search-ui   : http://localhost:5001/
```

## 5. Try it out

```bash
curl -sS -X POST http://localhost:8001/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"vector quantization","mode":"hybrid","lang":"auto","size":5}'
```

`mode` ∈ {`bm25`, `bm25_rerank`, `semantic`, `hybrid`}.
`lang` ∈ {`auto`, `en`, `fr`}.

