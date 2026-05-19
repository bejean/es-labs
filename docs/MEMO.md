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
