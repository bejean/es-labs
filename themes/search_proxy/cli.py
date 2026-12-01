"""CLI search_proxy.

    python -m themes.search_proxy setup   --engine os --lang fr
    python -m themes.search_proxy ingest  --engine es,os --input data/output-clean/elastic-blog-fr \
                                          --index crawl-semantic-m3-fr-elastic-blog-fr
    python -m themes.search_proxy query   --engine os --mode hybrid --lang fr --index ... "requête"
    python -m themes.search_proxy compare --engine es,os,solr,solr-chunks --mode hybrid --lang fr --index ... \
                                          (--queries-file docs/tests/queries-test.txt | "requête")
    python -m themes.search_proxy check   --engine es,os,solr --index ... [--input data/output-clean/...]
    python -m themes.search_proxy backfill-firstp --engine es,os --index ...   (champ rerank_firstp)

Modes *_rerank : `--rerank-input title_meta|firstp|maxp` choisit le texte reranké
(titre + meta_description, FirstP, MaxP ; spec §4.8).

Solr : `solr` (1 vecteur par document, natif) et `solr-chunks` (chunks vectorisés
par l'application, fallback) lisent le même core ; une ingestion `--engine solr`
alimente les deux.
"""
import argparse
import sys
import textwrap
from typing import List

from .backends import ENGINES, MODES, SearchResult, build_backend
from .backends.rerank_input import RERANK_INPUTS


def _engines(value: str) -> List[str]:
    engines = [e.strip() for e in value.split(",") if e.strip()]
    for e in engines:
        if e not in ENGINES:
            raise argparse.ArgumentTypeError(f"moteur inconnu : {e} (attendus : {', '.join(ENGINES)})")
    return engines


def _short(text, width):
    text = (text or "").replace("\n", " ")
    return text if len(text) <= width else text[: width - 1] + "…"


def _print_result(r: SearchResult) -> None:
    flag = " [fallback]" if r.fallback else ""
    print(f"[{r.engine}] {r.mode}{flag} — {r.total} hits, {r.took_ms:.0f} ms")
    for i, h in enumerate(r.hits, 1):
        print(f"  {i:2}. {h['score']:8.4f}  {_short(h['title'], 70)}  ({h['id']})")


def _compare(results: List[SearchResult], size: int) -> None:
    width = 46
    print("  ".join(f"{'#':>2} " + f"[{r.engine}] {r.mode} · {r.took_ms:.0f} ms".ljust(width) for r in results))
    for i in range(size):
        cells = []
        for r in results:
            h = r.hits[i] if i < len(r.hits) else None
            cells.append(f"{i + 1:>2} " + (_short(h["title"], width) if h else "").ljust(width))
        print("  ".join(cells))
    flags = [r.engine for r in results if r.fallback]
    if flags:
        print(f"  fallback applicatif : {', '.join(flags)}")
    ref = {h["id"] for h in results[0].hits} if results else set()
    for r in results[1:]:  # recouvrement de chaque moteur avec le premier
        common = len(ref & {h["id"] for h in r.hits})
        print(f"  recouvrement top-{size} {results[0].engine}/{r.engine} : {common}/{size}")


def _check(backends, index: str, source: str = None) -> int:
    """Affiche le contrôle d'identité ; code de sortie 1 en cas d'écart."""
    from .check import diff_ids
    sets = {}
    if source:
        from shared.indexer.elasticsearch_indexer import iter_docs
        sets[f"source {source}"] = {d.get("id") for d in iter_docs(source, 0)}
    seen = set()
    for b in backends:  # solr et solr-chunks lisent le même core : un seul contrôle
        key = "solr" if b.name.startswith("solr") else b.name
        if key not in seen:
            seen.add(key)
            sets[key] = b.ids(index)
    rows = diff_ids(sets)
    print(f"Contrôle d'identité de {index} (référence : {rows[0]['name']})")
    for r in rows:
        state = "référence" if r["reference"] else ("identique" if r["ok"] else
                f"{len(r['missing'])} manquant(s), {len(r['extra'])} en trop")
        print(f"  {r['name']:<45} {r['count']:>8} documents  {state}")
        for label, ids in (("manquants", r["missing"]), ("en trop", r["extra"])):
            if ids:
                print(f"      {label} (10 premiers) : {', '.join(ids[:10])}")
    return 0 if all(r["ok"] for r in rows) else 1


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="search-proxy", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="schéma, modèles et pipelines natifs (idempotent)")
    s.add_argument("--engine", type=_engines, required=True)
    s.add_argument("--lang", choices=["fr", "en"], required=True)

    s = sub.add_parser("ingest", help="indexer un dossier de sortie crawler nettoyée")
    s.add_argument("--engine", type=_engines, required=True)
    s.add_argument("--input", required=True, help="ex. data/output-clean/elastic-blog-fr")
    s.add_argument("--index", required=True, help="ex. crawl-semantic-m3-fr-elastic-blog-fr")
    s.add_argument("--max-docs", type=int, default=0)
    s.add_argument("--batch-size", type=int, default=20)

    s = sub.add_parser("check", help="mêmes documents dans chaque moteur (et dans le dossier source) ?")
    s.add_argument("--engine", type=_engines, required=True)
    s.add_argument("--index", required=True)
    s.add_argument("--input", help="dossier source (référence) ; sinon le 1er moteur")

    s = sub.add_parser("backfill-firstp", help="ajoute rerank_firstp (FirstP) aux documents existants")
    s.add_argument("--engine", type=_engines, required=True)
    s.add_argument("--index", required=True)
    s.add_argument("--batch-size", type=int, default=500)

    for name in ("query", "compare"):
        s = sub.add_parser(name)
        s.add_argument("--engine", type=_engines, required=True)
        s.add_argument("--mode", choices=MODES, required=True)
        s.add_argument("--lang", choices=["fr", "en"], required=True)
        s.add_argument("--index", required=True)
        s.add_argument("--size", type=int, default=10)
        s.add_argument("--rerank-input", choices=RERANK_INPUTS, default="title_meta",
                       help="texte reranké des modes *_rerank (défaut : title_meta)")
        if name == "compare":
            s.add_argument("--queries-file", help="une requête par ligne (# = commentaire)")
            s.add_argument("query", nargs="?")
        else:
            s.add_argument("query")

    args = p.parse_args(argv)
    backends = [build_backend(e) for e in args.engine]

    if args.cmd == "setup":
        for b in backends:
            b.setup(args.lang)
    elif args.cmd == "ingest":
        from shared.indexer.elasticsearch_indexer import iter_docs
        for b in backends:
            print(f"[{b.name}] ingestion de {args.input} → {args.index}")
            n = b.ingest(iter_docs(args.input, args.max_docs), args.index, args.batch_size)
            print(f"[{b.name}] {n} documents")
    elif args.cmd == "check":
        sys.exit(_check(backends, args.index, args.input))
    elif args.cmd == "backfill-firstp":
        for b in backends:
            print(f"[{b.name}] rerank_firstp → {args.index}")
            print(f"[{b.name}] {b.backfill_firstp(args.index, args.batch_size)} documents")
    elif args.cmd == "query":
        for b in backends:
            _print_result(b.search(args.mode, args.query, args.lang, args.index, args.size,
                                   rerank_input=args.rerank_input))
    else:
        if args.queries_file:
            with open(args.queries_file, encoding="utf-8") as f:
                queries = [l.strip() for l in f if l.strip() and not l.lstrip().startswith("#")]
        elif args.query:
            queries = [args.query]
        else:
            sys.exit("compare : fournir une requête ou --queries-file")
        for q in queries:
            print("\n" + textwrap.shorten(f"» {q}", 110))
            _compare([b.search(args.mode, q, args.lang, args.index, args.size, rerank_input=args.rerank_input)
                      for b in backends], args.size)
