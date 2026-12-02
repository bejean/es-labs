"""Rappel du kNN HNSW de Solr face à un calcul exhaustif, selon la segmentation.

usage (depuis la racine) : python3 themes/search_proxy/poc/knn-recall-solr.py <libellé>
Prérequis : core Solr crawl-semantic-m3-fr-elastic-blog-fr ingéré (lot 3), tei-embed sur :8090.
Résultats commentés : docs/etude-comparative-ecarts-moteurs.md §7.
"""
import json, math, os, sys, urllib.parse, urllib.request

S = os.environ.get("SOLR_CORE_URL", "http://host.docker.internal:8983/solr/crawl-semantic-m3-fr-elastic-blog-fr")
TEI = os.environ.get("TEI_EMBED_URL", "http://host.docker.internal:8090") + "/v1/embeddings"
QUERIES = [
    "comment améliorer la pertinence de la recherche sémantique",
    "surveiller les performances d'une application avec l'APM",
    "sécuriser un cluster Elasticsearch",
    "analyser des logs avec Kibana",
    "recherche vectorielle et embeddings",
    "migrer vers une nouvelle version de la Suite Elastic",
    "détection d'anomalies par machine learning",
    "indexer des documents PDF",
    "réduire les coûts de stockage avec les snapshots",
    "observabilité des conteneurs Kubernetes",
]


def get(path, **params):
    return json.load(urllib.request.urlopen(f"{S}{path}?{urllib.parse.urlencode(params)}"))


def post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=300))


def norm(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


segs = get("/admin/segments", wt="json")["segments"]
print(f"[{sys.argv[1]}] {len(segs)} segments : {sorted((s['size'] for s in segs.values()), reverse=True)}")

docs = get("/select", q="*:* -_nest_path_:*", fl="id,body_vector", rows=1000, wt="json")["response"]["docs"]
vecs = {d["id"]: norm(d["body_vector"]) for d in docs}
chunks = get("/select", q="_nest_path_:*", fl="id,chunk_vector", rows=10000, wt="json")["response"]["docs"]
cvecs = [(c["id"].split("#")[0], norm(c["chunk_vector"])) for c in chunks]

qv = [norm(e["embedding"]) for e in post(TEI, {"input": QUERIES, "model": "BAAI/bge-m3"})["data"]]
K = 5
tot = {}
for q, v in zip(QUERIES, qv):
    exact_doc = [i for i, _ in sorted(vecs.items(), key=lambda kv: -dot(v, kv[1]))[:K]]
    best = {}
    for pid, cv in cvecs:
        best[pid] = max(best.get(pid, -2), dot(v, cv))
    exact_chunk = [i for i, _ in sorted(best.items(), key=lambda kv: -kv[1])[:K]]
    row = []
    for label, topk, exact, chunked in (("doc topK=5", 5, exact_doc, False), ("doc topK=50", 50, exact_doc, False),
                                        ("chunk topK=5", 5, exact_chunk, True), ("chunk topK=15", 15, exact_chunk, True),
                                        ("chunk topK=50", 50, exact_chunk, True)):
        if chunked:
            params = {"q": "{!parent which=$p score=max v=$c}", "p": "*:* -_nest_path_:*",
                      "c": f"{{!knn_text_to_vector model=bge-m3 f=chunk_vector topK={topk} childrenOf=$p}}{q}"}
        else:
            params = {"q": f"{{!knn_text_to_vector model=bge-m3 f=body_vector topK={topk}}}{q}"}
        got = [d["id"] for d in get("/select", fl="id", rows=K, wt="json", **params)["response"]["docs"]]
        r = len(set(got) & set(exact)) / K
        tot[label] = tot.get(label, 0) + r
        row.append(f"{label}: {r:.1f}")
    print(f"  {q[:45]:45}  " + "  ".join(row))
print("  rappel@5 moyen : " + "  ".join(f"{k} = {v / len(QUERIES):.2f}" for k, v in tot.items()))
