#!python

import os
import json
import time
import argparse
import urllib3
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from elasticsearch import Elasticsearch, helpers, ConnectionError, ConnectionTimeout

# === DIAGNOSTIC HELPERS ===
def mask_password(password):
    if not password:
        return "(empty)"
    if len(password) <= 2:
        return "***"
    return password[:2] + "***"

def connection_info(es_host, es_username, es_password):
    return f"url={es_host} user={es_username} password={mask_password(es_password)}"

def _fmt_duration(seconds):
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    return f"{m}m{s:02d}s" if m else f"{s}s"

# === FUNCTION TO PREPARE BULK ACTIONS ===
def generate_bulk_actions(docs, index_name, pipeline):
    for doc in docs:
        action = {
            "_index": index_name,
            "_id": doc.get("id"),
            "_source": doc
        }
        if pipeline:
            action["pipeline"] = pipeline
        yield action

# === LAZY AGGREGATION ACROSS FILES ===
def iter_docs(directory, max_doc):
    """Yield documents one by one across all .json files in `directory`.

    Stops as soon as `max_doc` documents have been yielded (0 means no limit)."""
    doc_count = 0
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith(".json"):
            continue

        filepath = os.path.join(directory, filename)
        print(f"Processing {filepath}")
        with open(filepath, 'r', encoding='utf-8') as file:
            try:
                data = json.load(file)
            except json.JSONDecodeError as e:
                print(f"Error parsing {filename}: {e}")
                continue

        if not isinstance(data, list):
            data = [data]

        for doc in data:
            yield doc
            doc_count += 1
            if max_doc > 0 and doc_count >= max_doc:
                return

def count_docs(directory, max_doc):
    """Count documents across all .json files (respecting max_doc), for progress %."""
    total = 0
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith(".json"):
            continue
        filepath = os.path.join(directory, filename)
        with open(filepath, 'r', encoding='utf-8') as file:
            try:
                data = json.load(file)
            except json.JSONDecodeError:
                continue
        total += len(data) if isinstance(data, list) else 1
        if max_doc > 0 and total >= max_doc:
            return max_doc
    return total

def iter_batches(docs, bulk_size):
    """Group documents into lists of `bulk_size`, regardless of file boundaries."""
    batch = []
    for doc in docs:
        batch.append(doc)
        if len(batch) >= bulk_size:
            yield batch
            batch = []
    if batch:
        yield batch

# === INDEX A SINGLE BATCH ===
def index_batch(es, batch, index_name, pipeline):
    actions = generate_bulk_actions(batch, index_name, pipeline)
    success_count, failed_items = helpers.bulk(
        es, actions,
        stats_only=False,
        raise_on_error=False,
        max_retries=3,
        initial_backoff=2,
        max_backoff=60,
    )
    return success_count, failed_items

# --- Main Processing
def main(directory, index_name, pipeline, es_host, es_username, es_password, bulk_size, max_doc, concurrent, verify_certs, ca_certs, timeout, refresh_interval):

    # Connect to your cluster
    es_kwargs = {
        "basic_auth": (es_username, es_password),
        "verify_certs": verify_certs,
        "ssl_show_warn": verify_certs,
        "request_timeout": timeout,
    }
    if ca_certs:
        es_kwargs["ca_certs"] = ca_certs

    es = Elasticsearch(es_host, **es_kwargs)

    # === Fail fast on a broken connection, with a clear diagnostic
    diag = connection_info(es_host, es_username, es_password)
    try:
        es.info()
    except (ConnectionError, ConnectionTimeout) as e:
        print(f"FATAL: cannot connect to Elasticsearch — {type(e).__name__}: {e}")
        print(f"       connection: {diag}")
        exit(1)

    # === Disable/adjust refresh during bulk indexing; restore the original value afterwards.
    manage_refresh = es.indices.exists(index=index_name)
    original_refresh = None
    if manage_refresh:
        idx_settings = es.indices.get_settings(index=index_name)
        original_refresh = idx_settings[index_name]["settings"]["index"].get("refresh_interval")
        es.indices.put_settings(index=index_name, settings={"refresh_interval": refresh_interval})
        print(f"refresh_interval set to '{refresh_interval}' for bulk indexing "
              f"(original: {original_refresh if original_refresh is not None else 'default'})")
    else:
        print(f"Warning: index '{index_name}' does not exist yet; "
              f"skipping refresh_interval management (it will be auto-created by the bulk).")

    total_docs = count_docs(directory, max_doc)
    print(f"Total documents to index: {total_docs}")

    total_success = 0
    total_failed = 0
    total_read = 0    # documents extraits des fichiers (avancée de la lecture)
    total_sent = 0    # documents dont le bulk est terminé
    sent_history = deque()   # (elapsed, total_sent) pour le débit glissant 1 min

    def _handle(done_futures):
        nonlocal total_success, total_failed, total_sent
        for f in done_futures:
            exc = f.exception()
            if isinstance(exc, (ConnectionError, ConnectionTimeout)):
                print(f"\nFATAL: connection error — {type(exc).__name__}: {exc}")
                print(f"       connection: {diag}")
                exit(1)
            if exc is not None:
                print(f"Error processing bulk: {type(exc).__name__}: {exc}")
                continue
            success_count, failed_items = f.result()
            total_success += success_count
            total_sent += success_count + len(failed_items)
            if failed_items:
                total_failed += len(failed_items)
                print(f"Warning: {failed_items[0]['index']['error']['reason']} ({len(failed_items)} failed)")
        pct = (total_sent / total_docs * 100) if total_docs else 100.0
        elapsed = time.perf_counter() - start_time
        rate = total_sent / elapsed if elapsed > 0 else 0          # docs/s depuis le début

        # docs/s sur la dernière minute (fenêtre glissante de 60 s)
        sent_history.append((elapsed, total_sent))
        while len(sent_history) > 1 and sent_history[1][0] <= elapsed - 60:
            sent_history.popleft()
        t0, s0 = sent_history[0]
        rate_1m = (total_sent - s0) / (elapsed - t0) if elapsed - t0 > 0 else rate

        remaining = (total_docs - total_sent) / rate if rate > 0 else 0
        print(f"Progress: read {total_read} | sent {total_sent}/{total_docs} "
              f"({pct:.1f}%) | {rate:.1f} doc/s avg | {rate_1m:.1f} doc/s (1m) | "
              f"elapsed {_fmt_duration(elapsed)} | ETA {_fmt_duration(remaining)}")

    # === Aggregate batches across files and index them (optionally in parallel)
    start_time = time.perf_counter()
    try:
        batches = iter_batches(iter_docs(directory, max_doc), bulk_size)
        with ThreadPoolExecutor(max_workers=concurrent) as ex:
            inflight = set()
            max_inflight = concurrent * 2      # light read/index pipelining
            for batch in batches:
                total_read += len(batch)
                inflight.add(ex.submit(index_batch, es, batch, index_name, pipeline))
                if len(inflight) >= max_inflight:
                    done, inflight = wait(inflight, return_when=FIRST_COMPLETED)
                    _handle(done)
            _handle(wait(inflight)[0])         # drain remaining futures
    finally:
        if manage_refresh:
            es.indices.put_settings(index=index_name, settings={"refresh_interval": original_refresh})
            es.indices.refresh(index=index_name)
            print(f"refresh_interval restored to "
                  f"{original_refresh if original_refresh is not None else 'default'}")
        elif es.indices.exists(index=index_name):
            es.indices.put_settings(index=index_name, settings={"refresh_interval": "1s"})
            es.indices.refresh(index=index_name)
            print("refresh_interval set to '1s' for newly created index")

    print(f"\nDone: {total_success} documents indexed, {total_failed} failed.")


if __name__ == "__main__":
    # === CONFIGURATION ===
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    parser = argparse.ArgumentParser(description="Crawler post process script.")
    parser.add_argument("--input", required=True, type=str,
                        help="Input directory")
    parser.add_argument("--index", required=True, type=str,
                        help="ES index name")
    parser.add_argument("--host", required=True, type=str,
                        help="ES host:port")
    parser.add_argument("--user", required=True, type=str,
                        help="ES username")
    parser.add_argument("--password", required=True, type=str,
                        help="ES password")
    parser.add_argument('--pipeline', required=False, type=str,
                        help="Ingest pipeline")
    parser.add_argument("--bulk_size", required=False, default=10, type=int,
                        help="ES bulk size: number of documents sent per bulk request, aggregated across file boundaries (groups small files, splits large ones). For semantic_text indices using ELSER/E5, prefer --bulk_size 5 to reduce inference pressure per request)")
    parser.add_argument("--concurrent", required=False, default=1, type=int,
                        help="Number of bulk batches indexed in parallel (default 1). For semantic_text indices using ELSER/E5, keep this low to limit inference pressure and avoid 429s.")
    parser.add_argument("--timeout", required=False, default=120, type=int,
                        help="Per-request timeout in seconds (raise for semantic_text indices using ELSER/E5).")
    parser.add_argument("--refresh-interval", required=False, default="-1", type=str,
                        help="Value for index.refresh_interval applied before bulk indexing and "
                             "restored to the original value afterwards. Default '-1' disables refresh "
                             "during indexing for throughput; restored at the end (also on error). "
                             "Accepts e.g. '-1', '1s', '30s'. Only applied when the index already exists.")
    parser.add_argument("--max_doc", required=False, default=0, type=int,
                        help="maximum number of document to be indexed (0 means no limit)")
    parser.add_argument("--no-verify-certs", required=False, action="store_true",
                        help="Disable TLS certificate verification (use for self-signed clusters)")
    parser.add_argument("--ca-cert", required=False, type=str, default=None,
                        help="Path to a CA certificate bundle to verify the cluster certificate")

    args = parser.parse_args()
    directory = args.input
    index_name = args.index
    es_host = args.host
    es_username = args.user
    es_password = args.password
    bulk_size = args.bulk_size
    max_doc = args.max_doc
    concurrent = args.concurrent
    pipeline = args.pipeline
    verify_certs = not args.no_verify_certs
    ca_certs = args.ca_cert
    timeout = args.timeout
    refresh_interval = args.refresh_interval

    if not os.path.exists(directory):
        print(f"Error: Input directory not found {directory}")
        exit()

    main(directory, index_name, pipeline, es_host, es_username, es_password, bulk_size, max_doc, concurrent, verify_certs, ca_certs, timeout, refresh_interval)
