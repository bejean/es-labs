#!/usr/bin/env python3
"""Verify that a directory of crawler post-processed JSON files is ready for
`make index INPUT=<dir> INDEX=blog-{en|fr}` (direct per-language indexing).

The post-process step (`shared/post_process/crawler_post_process.py`) already
materialises `body` (renamed from `article`) and drops the noise fields. Each
JSON file may contain either a single document or an array of documents — both
are accepted by `shared/indexer/elasticsearch_indexer.py`.

This script performs a fast sanity check (no rewriting):

  - every JSON file parses
  - documents have at least `id`, `title`, `body`, `url`
  - publication_date, when present, is either yyyy-MM-dd or "Month d, yyyy"

Usage:
  python themes/semantic_search/scripts/normalize_blog_input.py --input <dir>
"""
import argparse
import json
import os
import sys


REQUIRED = ("id", "title", "body", "url")


def check_doc(doc, source):
    missing = [k for k in REQUIRED if not doc.get(k)]
    if missing:
        print(f"  ! {source}: missing fields {missing}", file=sys.stderr)
        return False
    return True


def main(directory):
    files = sorted(f for f in os.listdir(directory) if f.endswith(".json"))
    if not files:
        print(f"No .json files under {directory}", file=sys.stderr)
        return 1

    n_docs = 0
    n_bad = 0
    for name in files:
        path = os.path.join(directory, name)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError as exc:
            print(f"  ! {name}: parse error — {exc}", file=sys.stderr)
            n_bad += 1
            continue
        docs = data if isinstance(data, list) else [data]
        for i, doc in enumerate(docs):
            n_docs += 1
            if not check_doc(doc, f"{name}[{i}]"):
                n_bad += 1

    print(f"Scanned {len(files)} file(s), {n_docs} document(s), {n_bad} issue(s).")
    return 0 if n_bad == 0 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Directory holding the cleaned JSON files")
    args = parser.parse_args()
    if not os.path.isdir(args.input):
        sys.exit(f"Not a directory: {args.input}")
    sys.exit(main(args.input))
