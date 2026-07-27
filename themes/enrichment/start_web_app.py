#!/usr/bin/env python3
"""Entry-point for the enrichment Flask web app (port 5000)."""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent  # themes/enrichment/ -> labs/
sys.path.insert(0, str(PROJECT_ROOT))
import config  # noqa: F401  — wires sys.path for themed modules

sys.path.insert(0, str(Path(__file__).parent / "sample_web_app"))

if __name__ == "__main__":
    from app import app

    print("Starting ElasticStack NLP Lab Web Application (enrichment)...")
    print(f"  project root: {PROJECT_ROOT}")
    print(f"  url: http://localhost:5000")

    app.run(host="0.0.0.0", port=5000, debug=True)
