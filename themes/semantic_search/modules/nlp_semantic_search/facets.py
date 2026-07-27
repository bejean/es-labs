"""Query-scoped, multi-select faceted aggregations for the comparison UI.

Each facet aggregation applies the lexical ``multi_match`` of the query **plus
the filters of the OTHER facets** but not its own — so selecting one author
still surfaces the remaining authors (usable multi-select).
"""
from .base_semantic_search import BaseSemanticSearch
from .bm25 import build_bm25_query


TERMS_SIZE = 50


def build_facets_body(query, filters):
    # Sans requête (sélection d'un index) : ``match_all`` → chaque agg couvre
    # tout l'index. Avec requête (API directe) : ``multi_match`` seul, sans filtres.
    base = build_bm25_query(query, []) if query else {"match_all": {}}
    clauses = BaseSemanticSearch._filter_clauses_by_facet(filters)

    def ctx(exclude):                            # base query + filtres des AUTRES facettes
        others = [c for k, c in clauses.items() if k != exclude]
        return {"bool": {"must": [base], "filter": others}}

    return {
        "size": 0,
        "aggs": {
            "author":   {"filter": ctx("author"),
                         "aggs": {"v": {"terms": {"field": "author.keyword", "size": TERMS_SIZE}}}},
            "url_host": {"filter": ctx("url_host"),
                         "aggs": {"v": {"terms": {"field": "url_host.keyword", "size": TERMS_SIZE}}}},
            "years":    {"filter": ctx("years"),
                         "aggs": {"v": {"date_histogram": {
                             "field": "publication_date", "calendar_interval": "year",
                             "format": "yyyy", "min_doc_count": 1}}}},
        },
    }


def parse_facets(resp):
    aggs = resp["aggregations"]
    terms = lambda name: [{"key": b["key"], "doc_count": b["doc_count"]}
                          for b in aggs[name]["v"]["buckets"]]
    years = [{"year": int(b["key_as_string"]), "doc_count": b["doc_count"]}
             for b in aggs["years"]["v"]["buckets"]]
    return {"author": terms("author"), "url_host": terms("url_host"), "years": years}
