# Semantic Search API — reference

FastAPI service (port `8001`) backing the bilingual blog search prototype.
Swagger UI: <http://localhost:8001/docs>.

## Endpoints

| Method | Path                | Purpose                              |
| ------ | ------------------- | ------------------------------------ |
| GET    | `/api/health`       | Liveness + uptime                    |
| POST   | `/api/search`       | Unified search (4 modes, 2 languages)|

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
| size    | int     | no       | 10       | 1–50                                                                   |
| filters | object  | no       | —        | All filter fields are optional; combined with AND                      |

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
      "author":           ["Benjamin Trent"]
    }
  ],
  "total":   42,
  "mode":    "hybrid",
  "lang":    "en",
  "took_ms": 215
}
```

### Modes — what the backend does

| Mode          | ES retriever / query                                                                                    |
| ------------- | ------------------------------------------------------------------------------------------------------- |
| `bm25`        | `multi_match` over `title^3, meta_description^2, headings^2, body`                                      |
| `bm25_rerank` | `text_similarity_reranker` retriever wrapping a BM25 `standard` retriever (top-50 → rerank-en/rerank-fr)|
| `semantic`    | `semantic` query on `body_semantic` (ELSER for en, multilingual-E5 for fr)                              |
| `hybrid`      | `rrf` retriever over [BM25 standard, semantic standard]; rank_window=50, rank_constant=60               |

Index pick is implicit: `BLOG_INDEX_EN` (default `crawl-semantic-en-*`) for
`lang=en`, `BLOG_INDEX_FR` (default `crawl-semantic-fr-*`) for `lang=fr`.
`rerank-fr` is only created if `make crawl-setup-rerank-fr` has been run (Eland
import — see `elasticsearch/README.md`).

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
