#!/usr/bin/env python3
"""Diagnose the inference endpoints the search stack needs for the configured indices.

For each language it:
  1. resolves the ``CRAWL_INDEX_{EN,FR}`` patterns to the indices that exist on the
     cluster (same resolution the app uses),
  2. reads each index mapping and collects the ``semantic_text`` fields'
     ``inference_id`` / ``search_inference_id`` (the endpoints *declared in the
     templates*, e.g. ``elser-en`` / ``e5-multi`` / ``bge-m3``),
  3. adds the reranker each search mode uses for that language — ``rerank-en`` for
     EN, ``rerank-fr`` for FR (used by ``bm25_rerank`` / ``hybrid_rerank``; these
     are *not* declared in the mappings),

then verifies every collected endpoint exists (``GET /_inference/<id>`` → 200).
Exit code 0 = all available, 1 = at least one missing / resolution problem,
2 = cluster unreachable.

Stdlib only (host tool). Reads ``CRAWL_INDEX_*`` from the real environment, else
from ENV_FILE (default ``./.env``). Pattern parsing mirrors
``BaseSemanticSearch._index_patterns_for``.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

ES_URL = os.environ.get("ES_URL", "http://localhost:9200").rstrip("/")
ES_USER = os.environ.get("ES_USER", "elastic")
ES_PASSWORD = os.environ.get("ES_PASSWORD", "elastic")
ENV_FILE = os.environ.get("ENV_FILE", ".env")

# Reranker endpoint each language's rerank modes call (mirrors the retrievers).
RERANK_BY_LANG = {"en": "rerank-en", "fr": "rerank-fr"}

GREEN, RED, YELLOW, BOLD, RESET = "\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[0m"


def _auth_header() -> str:
    return "Basic " + base64.b64encode(f"{ES_USER}:{ES_PASSWORD}".encode()).decode()


def es_get(path: str):
    """GET ``path`` on the cluster → ``(status, parsed_json_or_None)``.

    Returns ``(status, None)`` for non-2xx HTTP responses (e.g. 404). Raises
    ``URLError`` when the cluster is unreachable (handled by the caller).
    """
    req = urllib.request.Request(ES_URL + path, headers={"Authorization": _auth_header()})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as exc:
        return exc.code, None


def env_value(key: str):
    """Value of ``key`` from the real environment, else from ENV_FILE."""
    if key in os.environ:
        return os.environ[key]
    try:
        with open(ENV_FILE, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, _, value = line.partition("=")
                if name.strip() == key:
                    return value.strip()
    except FileNotFoundError:
        pass
    return None


def parse_patterns(raw, default):
    """Mirror of ``BaseSemanticSearch._index_patterns_for`` (JSON array or bare string)."""
    if raw is None:
        return [default]
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        parsed = raw
    if isinstance(parsed, str):
        patterns = [parsed]
    else:
        patterns = [str(p).strip() for p in parsed if str(p).strip()]
    return patterns or [default]


def semantic_inference_ids(mapping_props, out):
    """Recursively collect inference ids of every ``semantic_text`` field."""
    for spec in mapping_props.values():
        if not isinstance(spec, dict):
            continue
        if spec.get("type") == "semantic_text":
            for key in ("inference_id", "search_inference_id"):
                if spec.get(key):
                    out.add(spec[key])
        if isinstance(spec.get("properties"), dict):
            semantic_inference_ids(spec["properties"], out)


def main() -> int:
    # inference_id -> list of human-readable reasons it is required.
    required = {}
    problems = False

    for lang in ("en", "fr"):
        raw = env_value(f"CRAWL_INDEX_{lang.upper()}")
        patterns = parse_patterns(raw, f"crawl-semantic-{lang}-*")
        print(f"\n{BOLD}▸ {lang.upper()}{RESET}  CRAWL_INDEX_{lang.upper()}={raw or '(unset)'}")
        print(f"  patterns: {', '.join(patterns)}")

        try:
            status, rows = es_get(
                f"/_cat/indices/{','.join(patterns)}"
                "?h=index&format=json&expand_wildcards=open"
            )
        except urllib.error.URLError as exc:
            print(f"{RED}  cluster unreachable at {ES_URL}: {exc}{RESET}")
            return 2
        indices = [r["index"] for r in rows] if rows else []

        if not indices:
            print(f"{YELLOW}  no existing index matches these patterns{RESET}")
        for idx in sorted(indices):
            status, mapping = es_get(f"/{idx}/_mapping")
            found = set()
            if mapping:
                props = mapping.get(idx, {}).get("mappings", {}).get("properties", {})
                semantic_inference_ids(props, found)
            print(f"  index {idx}: semantic_text → {', '.join(sorted(found)) or '(none)'}")
            for inf_id in found:
                required.setdefault(inf_id, []).append(f"{idx} (semantic_text)")

        rerank_id = RERANK_BY_LANG[lang]
        required.setdefault(rerank_id, []).append(f"lang={lang} (bm25_rerank/hybrid_rerank)")

    # Availability of every required endpoint.
    print(f"\n{BOLD}▸ Inference endpoints required{RESET}")
    for inf_id in sorted(required):
        try:
            status, body = es_get(f"/_inference/{inf_id}")
        except urllib.error.URLError as exc:
            print(f"{RED}  cluster unreachable at {ES_URL}: {exc}{RESET}")
            return 2
        reasons = "; ".join(required[inf_id])
        if status == 200 and body and body.get("endpoints"):
            ep = body["endpoints"][0]
            detail = f"task_type={ep.get('task_type')} service={ep.get('service')}"
            print(f"  {GREEN}✓ {inf_id:<12}{RESET} available  ({detail})  ← {reasons}")
        else:
            problems = True
            print(f"  {RED}✗ {inf_id:<12} MISSING (HTTP {status}){RESET}  ← {reasons}")

    if problems:
        print(
            f"\n{RED}{BOLD}Diagnosis: missing inference endpoint(s).{RESET} "
            "Recreate them, e.g.:\n"
            "  make crawl-setup-semantic     # elser-en / e5-multi / rerank-en\n"
            "  make crawl-setup-rerank-fr    # rerank-fr (Eland import)\n"
            "  make crawl-setup-bge-m3       # bge-m3 (external embedding)"
        )
        return 1
    print(f"\n{GREEN}{BOLD}Diagnosis: all required inference endpoints are available.{RESET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
