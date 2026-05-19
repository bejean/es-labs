# Elasticsearch templates & pipelines

This directory holds the Elasticsearch artefacts used by the crawler indexing flow:
**composable index templates** (the current API, since ES 7.8) decomposed into
**component templates**, plus the NER ingest pipeline.

## Layout

```
elasticsearch/
├── components/                       # Reusable building blocks (component templates)
│   ├── crawler-settings.json         # shards/replicas
│   ├── crawler-mappings-base.json    # 16 common crawler fields (body, headings, url_*, dates…)
│   ├── crawler-mappings-ner.json     # tags.{MISC,ORG,PER,LOC}
│   └── crawler-mappings-semantic.json# title with semantic_text sub-field (+ keeps .keyword)
├── index-templates/                  # Compositions matching index patterns
│   ├── es-crawler-template-minimal.json   # crawler-*            (priority 100)
│   ├── es-crawler-template-ner.json       # crawler_ner-*        (priority 200)
│   └── es-crawler-template-semantic.json  # crawler_semantic-*   (priority 200)
└── pipelines/
    └── crawler-ner.json              # Ingest pipeline: distilroberta NER → tags.*
```

## Index patterns and what they produce

| Pattern              | Index template       | Mappings included                                   | Typical use                              |
| -------------------- | -------------------- | --------------------------------------------------- | ---------------------------------------- |
| `crawler-*`          | `crawler-minimal`    | base                                                | Plain crawler output                     |
| `crawler_ner-*`      | `crawler-ner`        | base + NER tags                                     | Crawler + NER pipeline (`crawler-ner`)   |
| `crawler_semantic-*` | `crawler-semantic`   | base + `title.semantic` (`semantic_text`)           | KNN / semantic search on titles          |

Because `crawler-*` also matches `crawler_ner-foo` and `crawler_semantic-foo`,
the specialised templates use `priority: 200` and the plain one uses `100`, so
Elasticsearch picks the right composition automatically.

## Install (legacy workflow — manual, curl)

> Standard install: `make crawler-setup`. The curl steps below document what runs under the hood.

Component templates must be uploaded **before** any index template that references them.

```bash
ES_URL=http://localhost:9200
ES_AUTH="-u elastic:elastic"

# 1. Component templates
for f in elasticsearch/components/*.json; do
  name=$(basename "$f" .json)
  curl -sS -X PUT "$ES_URL/_component_template/$name" $ES_AUTH \
       -H 'Content-Type: application/json' -d @"$f"
done

# 2. Index templates
declare -A NAMES=(
  [es-crawler-template-minimal.json]=crawler-minimal
  [es-crawler-template-ner.json]=crawler-ner
  [es-crawler-template-semantic.json]=crawler-semantic
)
for f in elasticsearch/index-templates/*.json; do
  name=${NAMES[$(basename "$f")]}
  curl -sS -X PUT "$ES_URL/_index_template/$name" $ES_AUTH \
       -H 'Content-Type: application/json' -d @"$f"
done

# 3. Ingest pipeline NER
curl -sS -X PUT "$ES_URL/_ingest/pipeline/crawler-ner" $ES_AUTH \
     -H 'Content-Type: application/json' -d @elasticsearch/pipelines/crawler-ner.json

# 4. Clean up the old legacy template if it still exists
curl -sS -X DELETE "$ES_URL/_template/crawler" $ES_AUTH || true
```

## Verify (quick check)

> Standard check: `make crawler-status`. The curl commands below show the underlying queries.

```bash
# Dry-run: see what mapping each pattern resolves to.
curl -sS $ES_AUTH "$ES_URL/_index_template/_simulate_index_template/crawler-foo"
curl -sS $ES_AUTH "$ES_URL/_index_template/_simulate_index_template/crawler_ner-foo"
curl -sS $ES_AUTH "$ES_URL/_index_template/_simulate_index_template/crawler_semantic-foo"

# List installed index templates
curl -sS $ES_AUTH "$ES_URL/_index_template/crawler-*"
```

## Adding a new component

1. Drop a new JSON in `components/`, e.g. `crawler-mappings-vectors.json`, wrapping the
   mapping in `{ "template": { "mappings": { "properties": { … } } }, "version": 1, "_meta": {…} }`.
2. Upload it: `curl -X PUT $ES_URL/_component_template/crawler-mappings-vectors -d @…`.
3. Reference it from an index template's `composed_of` array, bumping `version` and
   re-PUTting the index template.

Keep in mind that when two components define the same property, the later component
**replaces** that property entirely — there is no deep merge on `fields`. That's why
`crawler-mappings-semantic` redefines `title` in full (to preserve `.keyword`).

---

## Blog search prototype (semantic_search family)

Dedicated artefacts for the bilingual blog search demo. Sibling layout under
the same dirs:

```
elasticsearch/
├── components/
│   ├── blog-settings.json           # 1 shard, 0 replicas
│   ├── blog-mappings-common.json    # url, author, dates…
│   ├── blog-mappings-en.json        # english analyzer + body_semantic→elser-en
│   └── blog-mappings-fr.json        # french analyzer  + body_semantic→e5-multi
├── index-templates/
│   ├── blog-en-template.json        # pattern blog-en*  (priority 300)
│   └── blog-fr-template.json        # pattern blog-fr*  (priority 300)
├── inference-endpoints/
│   ├── elser-en.json                # .elser_model_2     (sparse_embedding)
│   ├── e5-multi.json                # .multilingual-e5-small (text_embedding)
│   ├── rerank-en.json               # .rerank-v1         (rerank)
│   ├── rerank-fr.json               # bge-reranker-v2-m3 (rerank — Eland)
│   └── lang-ident.json              # lang_ident_model_1 (built-in deployment)
├── pipelines/
│   └── blog-router.json             # lang_ident → set _index=blog-{en|fr} → drop others
└── scripts/
    └── setup-blog-stack.sh          # bootstraps everything above (idempotent)
```

### Install order

```bash
# 1. Templates + inference + ingest pipeline + lang_ident_model_1 deployment
ES_URL=http://localhost:9200 ES_PASSWORD=elastic \
  bash elasticsearch/scripts/setup-blog-stack.sh

# 2. (optional) FR reranker via Eland — NOT part of the 100% native stack (see spec §6)
make blog-setup-rerank-fr

# 3. Index the bilingual corpus through blog-router
make blog-index   # = blog-index-en + blog-index-fr

# 4. Verify
make blog-status
```

### Verify

```bash
# All 4 native inference endpoints (rerank-fr appears once M5 has run)
curl -sS -u elastic:$ES_PASSWORD "$ES_URL/_inference/_all?pretty"

# Trained models must be `started`
curl -sS -u elastic:$ES_PASSWORD "$ES_URL/_cat/ml/trained_models?v&h=id,state"

# Templates simulate
curl -sS -u elastic:$ES_PASSWORD \
     "$ES_URL/_index_template/_simulate_index_template/blog-en-test?pretty"
curl -sS -u elastic:$ES_PASSWORD \
     "$ES_URL/_index_template/_simulate_index_template/blog-fr-test?pretty"

# Pipeline dry-run
curl -sS -u elastic:$ES_PASSWORD -H 'Content-Type: application/json' \
     "$ES_URL/_ingest/pipeline/blog-router/_simulate?pretty" \
     -d '{"docs":[{"_source":{"body":"This is a sample English sentence."}},
                   {"_source":{"body":"Ceci est une phrase d''exemple en français."}}]}'
```

### Notes

- `blog-mappings-{en,fr}.json` use `copy_to: body_semantic` so the same `body`
  field feeds both the analyzed BM25 index and the `semantic_text` field that
  triggers automatic inference at index time.
- Trial license is required for ELSER + Elastic Rerank (already enabled via
  `xpack.license.self_generated.type=trial` in `docker-compose.yml`).
- `rerank-fr` deliberately uses a Hugging Face model imported via Eland — it
  exists because the 100% native stack only ships an English reranker.
