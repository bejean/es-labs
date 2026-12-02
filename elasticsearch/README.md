# Elasticsearch templates & pipelines

This directory holds the Elasticsearch artefacts used to index crawler output:
**composable index templates** (the current API, since Elasticsearch 7.8) decomposed into
**component templates**, the ingest pipelines, and the inference endpoints.

The model is organised as **source (crawl) → feature → index target**, declined
per language (`en`/`fr`). A single base data model is shared by every feature;
the `en`/`fr` variants only differ by their analyzer (and, for semantic, the
embedding inference endpoint).

## Layout

```
elasticsearch/
├── components/                          # Reusable building blocks (component templates)
│   ├── crawler-settings.json            # shards / replicas (no default_pipeline)
│   ├── crawler-mappings-en.json         # base model, english analyzer
│   ├── crawler-mappings-fr.json         # base model, french analyzer
│   ├── crawler-mappings-ner.json        # tags.{MISC,ORG,PER,LOC}
│   ├── crawler-mappings-semantic-en.json# body(+copy_to) + body_semantic→elser-en + rerank_text
│   ├── crawler-mappings-semantic-fr.json# body(+copy_to) + body_semantic→e5-multi + rerank_text
│   ├── crawler-mappings-semantic-m3-en.json# body(+copy_to) + body_semantic→bge-m3 + rerank_text
│   └── crawler-mappings-semantic-m3-fr.json# body(+copy_to) + body_semantic→bge-m3 + rerank_text
├── index-templates/                     # Compositions matching index patterns
│   ├── crawl-en-template.json           # crawl-en-*             (priority 100)
│   ├── crawl-fr-template.json           # crawl-fr-*             (priority 100)
│   ├── crawl-en-ner-template.json       # crawl-ner-en-*         (priority 200, default_pipeline=crawler-ner)
│   ├── crawl-fr-ner-template.json       # crawl-ner-fr-*         (priority 200, default_pipeline=crawler-ner)
│   ├── crawl-en-semantic-template.json  # crawl-semantic-en-*    (priority 200, default_pipeline=rerank-text)
│   ├── crawl-fr-semantic-template.json  # crawl-semantic-fr-*    (priority 200, default_pipeline=rerank-text)
│   ├── crawl-en-semantic-m3-template.json# crawl-semantic-m3-en-* (priority 200, default_pipeline=rerank-text)
│   └── crawl-fr-semantic-m3-template.json# crawl-semantic-m3-fr-* (priority 200, default_pipeline=rerank-text)
├── inference-endpoints/                 # elser-en, e5-multi, bge-m3, rerank-en, rerank-fr, lang-ident
├── pipelines/
│   ├── crawler-ner.json                 # distilroberta NER → tags.*
│   └── rerank-text.json                 # title + meta_description → rerank_text
└── scripts/
    ├── lib.sh                           # shared helpers (put, ensure_inference, install_base_components)
    ├── setup-minimal-stack.sh           # base + crawl-{en,fr} templates
    ├── setup-ner-stack.sh               # base + NER mapping/templates + crawler-ner pipeline
    └── setup-semantic-stack.sh          # base + semantic mappings/templates + rerank-text + inference
```

## Index patterns and what they produce

| Feature   | Pattern                | Mappings included                          | default_pipeline | Index target example                     |
| --------- | ---------------------- | ------------------------------------------ | ---------------- | ---------------------------------------- |
| minimal   | `crawl-en-*`           | base (EN)                                  | —                | `crawl-en-elastic-blog`                  |
| minimal   | `crawl-fr-*`           | base (FR)                                  | —                | `crawl-fr-france-info`                   |
| +ner      | `crawl-ner-en-*`       | base (EN) + `tags.*`                       | `crawler-ner`    | `crawl-ner-en-elastic-blog`              |
| +ner      | `crawl-ner-fr-*`       | base (FR) + `tags.*`                       | `crawler-ner`    | `crawl-ner-fr-france-info`               |
| +semantic | `crawl-semantic-en-*`  | base (EN) + `body_semantic` (ELSER) + `rerank_text` | `rerank-text` | `crawl-semantic-en-elastic-search-labs`  |
| +semantic | `crawl-semantic-fr-*`  | base (FR) + `body_semantic` (E5) + `rerank_text`    | `rerank-text` | `crawl-semantic-fr-elastic-search-labs`  |
| +semantic | `crawl-semantic-m3-en-*` | base (EN) + `body_semantic` (BGE-M3) + `rerank_text` | `rerank-text` | `crawl-semantic-m3-en-elastic-search-labs` |
| +semantic | `crawl-semantic-m3-fr-*` | base (FR) + `body_semantic` (BGE-M3) + `rerank_text` | `rerank-text` | `crawl-semantic-m3-fr-elastic-search-labs` |

All patterns use a literal `crawl-` **prefix**: since no built-in Elasticsearch
template starts with `crawl`, these patterns cannot collide with the built-ins
(`logs-*`, `metrics-*`, `synthetics-*`, …) at any priority — a leading-wildcard
pattern like `*-crawl-en` would overlap them and be rejected. The 8 patterns are
also **mutually exclusive** (`crawl-en-*` does not match `crawl-ner-en-x` nor
`crawl-semantic-en-x` — the segment after `crawl-` is `ner-…`/`semantic-…`, not
`en-…`; likewise `crawl-semantic-fr-*` does not match `crawl-semantic-m3-fr-x` —
the `m3-` segment is intercalated), so each index resolves to exactly one
template. Priorities (100 for minimal, 200 for the others) are kept only for
clarity.

## Install

Three stacks, each idempotent (PUT = upsert) and each re-installs the base
components it depends on. Pick the feature(s) you need:

```bash
ES_URL=http://localhost:9200 ES_PASSWORD=elastic \
  bash elasticsearch/scripts/setup-minimal-stack.sh    # base + crawl-{en,fr}
ES_URL=http://localhost:9200 ES_PASSWORD=elastic \
  bash elasticsearch/scripts/setup-ner-stack.sh        # + NER (model must be deployed)
ES_URL=http://localhost:9200 ES_PASSWORD=elastic \
  bash elasticsearch/scripts/setup-semantic-stack.sh   # + semantic + inference endpoints
```

Standard install via the Makefile:

```bash
make crawl-setup-minimal
make crawl-setup-ner
make crawl-setup-semantic
make crawl-setup-rerank      # rerank-fr / rerank-en: bge-reranker-v2-m3 via tei-rerank (external hugging_face endpoints)
make crawl-setup-bge-m3      # optional: dense BGE-M3 endpoint (BAAI/bge-m3 via Eland) for crawl-semantic-m3-{en,fr}-*
```

- The NER stack requires the trained model
  `philschmid__distilroberta-base-ner-conll2003` to be deployed.
- The semantic stack creates the native inference endpoints `elser-en`
  (sparse) and `e5-multi` (dense). The rerankers `rerank-fr` and `rerank-en`
  are external `hugging_face` endpoints calling tei-rerank (`infer-host:8091`,
  `BAAI/bge-reranker-v2-m3`, GPU on laumou) — `make crawl-setup-rerank`. They
  used to run on the Elasticsearch ML node (Eland import for FR, `.rerank-v1` for EN): CPU
  only, ≈10 s for a 30-doc window vs ≈100 ms on TEI, and the same model as
  OpenSearch / Solr now (see `docs/etude-comparative-ecarts-moteurs.md` §10).
- The `crawl-semantic-m3-{en,fr}-*` templates wire `body_semantic` to the dense
  multilingual `bge-m3` endpoint (Eland import of `BAAI/bge-m3`, trained model
  id `baai__bge-m3`, `num_threads=2`). It is **additive**: the existing
  `crawl-semantic-{en,fr}-*` patterns keep using e5/ELSER. The endpoint is
  created by `make crawl-setup-bge-m3` (separate target, like the rerankers), which also installs the m3
  component/index templates — after the endpoint, so their `bbq_hnsw`
  `index_options` validate against its `model_settings`. `e5-multi` is set to `num_threads=2` to keep the
  ML budget within 16 once `bge-m3` is deployed.
- Trial license is required for ELSER + Elastic Rerank (already enabled via
  `xpack.license.self_generated.type=trial` in `docker-compose.yml`).

## Index a corpus

Each source directory is already single-language and indexed directly into the
target index, following the naming convention above:

```bash
make index INPUT=<dir-EN> INDEX=crawl-semantic-en-elastic-search-labs
make index INPUT=<dir-FR> INDEX=crawl-ner-fr-france-info
```

`semantic_text` triggers automatic inference at index time; the `rerank-text`
default_pipeline derives `rerank_text` (title + meta_description) for the
semantic feature, and the `crawler-ner` default_pipeline fills `tags.*` for the
NER feature.

## Verify

```bash
# Standard check: simulate the 6 patterns + list crawl-* templates
make crawl-status

# Search-stack check: every inference endpoint the search indices need is available.
# Resolves CRAWL_INDEX_{EN,FR} → existing indices → their semantic_text inference_id
# (elser-en/e5-multi/bge-m3) + the rerankers the modes use (rerank-en/rerank-fr),
# then verifies each exists. Exit 1 if any is missing (e.g. rerank-fr after a
# crawl-reset-inference). See elasticsearch/scripts/diagnose-inference.py.
make crawl-diagnosis

# Targeted manual check — resolves default_pipeline + body_semantic inference_id
curl -u elastic:$ES_PASSWORD -XPOST \
  localhost:9200/_index_template/_simulate_index/crawl-semantic-fr-x \
  | jq '.template.settings, .template.mappings.properties.body_semantic'
# → default_pipeline=rerank-text and body_semantic.inference_id=e5-multi

# Inference endpoints + trained models
curl -sS -u elastic:$ES_PASSWORD "$ES_URL/_inference/_all?pretty"
curl -sS -u elastic:$ES_PASSWORD "$ES_URL/_cat/ml/trained_models?v&h=id,state"
```

## Adding a new component

1. Drop a new JSON in `components/`, wrapping the mapping in
   `{ "template": { "mappings": { "properties": { … } } }, "version": 1, "_meta": {…} }`.
2. Upload it: `curl -X PUT $ES_URL/_component_template/<name> -d @…`.
3. Reference it from an index template's `composed_of` array, bumping `version`
   and re-PUTting the index template.

Keep in mind that when two components define the same property, the later
component **replaces** that property entirely — there is no deep merge on
`fields`. That's why `crawler-mappings-semantic-{en,fr}` redefines `body` in
full (to preserve `.keyword` while adding `copy_to: body_semantic`).
