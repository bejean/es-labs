# Semantic Search API — reference

FastAPI service (port `8001`) backing the bilingual blog search prototype.
Swagger UI: <http://localhost:8001/docs>.

## Endpoints

| Method | Path                | Purpose                              |
| ------ | ------------------- | ------------------------------------ |
| GET    | `/api/health`       | Liveness + uptime                    |
| GET    | `/api/indices`      | List existing indices for a language |
| POST   | `/api/search`       | Unified search (5 modes, 2 languages)|
| POST   | `/api/mark-semantic`| Highlight the query's lexical matches in one doc's passages |
| POST   | `/api/facets`       | Whole-index facets for an index      |
| POST   | `/api/rag`          | Retrieval-augmented generation       |
| GET    | `/api/proxy/engines`| Multi-engine: engines + capability matrix |
| GET    | `/api/proxy/indices`| Multi-engine: `crawl-semantic-m3-{lang}-*` indices per engine |
| GET    | `/api/proxy/facets` | Multi-engine: preselection values (authors, sections, years) of one engine's index |
| POST   | `/api/proxy/search` | Multi-engine: one engine × approach (± rerank), optional `filters`, `rerank_window`, `debug` |
| POST   | `/api/proxy/rag`    | Multi-engine: RAG over the hits of one result list |

The `/api/proxy/*` routes (page `/compare`) are documented in
[`docs/specs-search-multi-backend.md`](../../../docs/specs-search-multi-backend.md) §4.3 and §4.5
(preselection, rerank window, debug).

## `GET /api/indices`

Lists the concrete indices that currently exist and match the
`CRAWL_INDEX_{EN,FR}` patterns of the requested language. Used by the UI to
populate the index selector.

```
GET /api/indices?lang=fr
→ { "indices": ["crawl-semantic-fr-elastic-search-labs", "crawl-semantic-m3-fr-…"] }
```

| Param | Required | Notes                    |
| ----- | -------- | ------------------------ |
| lang  | yes      | `en` or `fr`             |

Returns a (possibly empty) `index:asc`-sorted list. `503` if the Elasticsearch client is
not initialised, `500` on a listing failure.

## `POST /api/search`

### Request body

```json
{
  "query":   "vector quantization",
  "lang":    "auto",
  "mode":    "hybrid",
  "size":    10,
  "filters": {
    "author":                 "James Gallagher",
    "url_host":               "www.elastic.co",
    "publication_date_from":  "2024-01-01",
    "publication_date_to":    "2025-06-30"
  }
}
```

| Field   | Type    | Required | Default  | Notes                                                                  |
| ------- | ------- | -------- | -------- | ---------------------------------------------------------------------- |
| query   | string  | yes      | —        | 1–2000 chars                                                           |
| lang    | string  | no       | `auto`   | `auto` ⇒ `lang_ident_model_1`; can be forced to `en` or `fr`           |
| mode    | string  | no       | `hybrid` | `bm25`, `bm25_rerank`, `semantic`, `hybrid`                            |
| size    | int     | no       | 10       | ≥ 1 (UI offers 10/20/30/40/50/100)                                     |
| filters | object  | no       | —        | All filter fields are optional; combined with AND                      |
| index   | string  | no       | —        | Concrete index to query; must match a `CRAWL_INDEX_{lang}` pattern (else 400). Omitted ⇒ all patterns joined as a multi-target |

The same optional `index` field is accepted by `POST /api/facets` and
`POST /api/rag`, with the same validation. On `/api/facets`, `query` is now
optional: omitted ⇒ facets are computed over the **whole index** (`match_all`),
which is how the UI loads them once per index selection.

### Response

```json
{
  "hits": [
    {
      "id":               "9a81a1b0…",
      "title":            "Scalar quantization optimized for vector databases - Elasticsearch Labs",
      "url":              "https://www.elastic.co/search-labs/blog/vector-db-optimized-scalar-quantization",
      "snippet":          "Optimizing <mark>scalar quantization</mark> for the vector database use case…",
      "score":            12.34,
      "publication_date": "2024-04-22",
      "author":           ["Benjamin Trent"],
      "semantic_snippets": ["…passage of body_semantic best aligned with the query…"],
      "rerank_score":     4.59
    }
  ],
  "total":   42,
  "mode":    "hybrid",
  "lang":    "en",
  "took_ms": 215
}
```

Per-hit evidence fields (to inspect *why* a document ranked):

| Field             | Type       | Notes                                                                                                   |
| ----------------- | ---------- | ------------------------------------------------------------------------------------------------------- |
| semantic_snippets | string[]   | Passages of `body_semantic` responsible for the match (native `semantic` highlighter, ordered by score). Populated for `semantic`/`hybrid`/`hybrid_rerank`; empty for the lexical `bm25`/`bm25_rerank`. |
| rerank_score      | float/null | Cross-encoder relevance of the query vs the hit. For `*_rerank` it is the Elasticsearch `_score`; for other modes it is one extra `_inference/rerank/{rerank-en\|rerank-fr}` pass. Unbounded logit (may be negative). `null` if the reranker endpoint is unavailable — the search still succeeds. |

### Modes — what the backend does

| Mode          | Elasticsearch retriever / query                                                                                    |
| ------------- | ------------------------------------------------------------------------------------------------------- |
| `bm25`        | `multi_match` over `title^3, meta_description^2, headings^2, body`                                      |
| `bm25_rerank` | `text_similarity_reranker` retriever wrapping a BM25 `standard` retriever (top-50 → rerank-en/rerank-fr)|
| `semantic`    | `semantic` query on `body_semantic` (ELSER for en, multilingual-E5 for fr)                              |
| `hybrid`      | `rrf` retriever over [BM25 standard, semantic standard]; rank_window=50, rank_constant=60               |

Index selection is **explicit**: `CRAWL_INDEX_{EN,FR}` are JSON arrays of index
names/glob patterns. The UI picks a **language**, calls `GET /api/indices` to
list the concrete indices matching that language's patterns, and sends the
chosen one as `index`. When `index` is omitted (direct API), every pattern is
joined into a multi-target search string.
`rerank-fr` / `rerank-en` are created by `make crawl-setup-rerank` (external
`hugging_face` endpoints → tei-rerank — see `elasticsearch/README.md`).

### Errors

| Status | Cause                                          |
| ------ | ---------------------------------------------- |
| 400    | Unknown `mode` or invalid `lang`               |
| 503    | Elasticsearch client not yet initialized       |
| 500    | Search request failed — full message in body   |

### Notes

- The Flask UI (port 5001) does not call this endpoint directly from the
  browser — it proxies through `POST /api/search-proxy` on the Flask side to
  avoid CORS and centralise auth surface.
- `body_semantic` is excluded from `_source` to keep payloads small (it can
  reach tens of KB per document).

## `POST /api/mark-semantic`

Wraps the query's **lexical matches** in `<mark>` for a single document's
`semantic_snippets`. Lets the UI show, passage by passage, whether a semantic hit
actually shares *words* with the query (large sense: case-, accent- and
gender/number-insensitive) or is a pure sense match — **no highlight anywhere ⇒
purely semantic**.

Called **on demand, per document** (when the user expands a hit's full passage);
`POST /api/search` returns no marks upfront.

### Request body

```json
{
  "query":    "réforme des retraites",
  "lang":     "fr",
  "snippets": ["La retraite et les réformes nationales du château."]
}
```

| Field    | Type     | Required | Default | Notes                                            |
| -------- | -------- | -------- | ------- | ------------------------------------------------ |
| query    | string   | yes      | —       | 1–2000 chars                                      |
| lang     | string   | no       | `auto`  | `auto` ⇒ `en`; can be forced to `en` or `fr`     |
| snippets | string[] | yes      | —       | ≤ 20 passages (the hit's `semantic_snippets`)    |

### Response

```json
{ "snippets": ["La <mark>retraite</mark> et les <mark>réformes</mark> nationales du château."] }
```

Each returned snippet is the input with `<mark>…</mark>` around every surface span
whose stem matches a query stem. Implementation: one index-independent `_analyze`
call (chain `standard` + `lowercase` + `asciifolding` + `stop` + `stemmer` [+
`elision` FR]) over `[query, *snippets]`, remapping global offsets back to each
passage. `_analyze` consumes **no ML** (no `index` field is needed).

The chain adds `asciifolding` (absent from the built-in index analyzer), so the
marking is deliberately a bit more tolerant than the index scoring (accent
insensitivity, by design).

Tolerant: any `_analyze` failure returns the snippets **unmarked** (never a 500).
`503` if the Elasticsearch client is not initialised.
