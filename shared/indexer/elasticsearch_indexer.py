#!python

import os
import json
import argparse
import urllib3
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

# --- Main Processing
def main(directory, index_name, pipeline, es_host, es_username, es_password, bulk_size, max_doc, verify_certs, ca_certs, timeout):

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

    # === Process each JSON files
    doc_count = 0
    for filename in sorted(os.listdir(directory)):
        if max_doc > 0 and doc_count >= max_doc:
            break

        if filename.endswith(".json"):
            filepath = os.path.join(directory, filename)
            with open(filepath, 'r', encoding='utf-8') as file:
                try:
                    print(f"Processing {filepath}")
                    data = json.load(file)
                    if not isinstance(data, list):
                        data = [data]
                    arr = data

                    bulk_count = 0
                    while True:
                        try:
                            print(f"bulk {bulk_count} ", end=" ")
                            batch = arr[bulk_count*bulk_size:(bulk_count+1)*bulk_size]
                            actions = generate_bulk_actions(batch, index_name, pipeline)
                            success_count, failed_items = helpers.bulk(
                                es, actions,
                                stats_only=False,
                                raise_on_error=False,
                                max_retries=3,
                                initial_backoff=2,
                                max_backoff=60,
                            )

                            if failed_items:
                                print(f"Warning: Error processing bulk {bulk_count}: {failed_items[0]['index']['error']['reason']}")

                            bulk_count+=1
                            doc_count+=len(batch)
                            if (bulk_count*bulk_size>=len(arr)) or (max_doc>0 and doc_count>=max_doc):
                                break

                        except (ConnectionError, ConnectionTimeout) as e:
                            print(f"\nFATAL: connection error on bulk {bulk_count} — {type(e).__name__}: {e}")
                            print(f"       connection: {diag}")
                            exit(1)
                        except Exception as e:
                            print(f"Error processing bulk {bulk_count}: {type(e).__name__}: {e}")
                            break

                    print(f"")

                except json.JSONDecodeError as e:
                    print(f"Error parsing {filename}: {e}")
                except Exception as e:
                    print(f"Error indexing {filename}: {e}")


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
                        help="ES bulk size (for semantic_text indices using ELSER/E5, prefer --bulk_size 5 to reduce inference pressure per request)")
    parser.add_argument("--timeout", required=False, default=120, type=int,
                        help="Per-request timeout in seconds (raise for semantic_text indices using ELSER/E5).")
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
    pipeline = args.pipeline
    verify_certs = not args.no_verify_certs
    ca_certs = args.ca_cert
    timeout = args.timeout

    if not os.path.exists(directory):
        print(f"Error: Input directory not found {directory}")
        exit()

    main(directory, index_name, pipeline, es_host, es_username, es_password, bulk_size, max_doc, verify_certs, ca_certs, timeout)
