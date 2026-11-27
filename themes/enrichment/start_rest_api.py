#!/usr/bin/env python3
"""Entry-point for the enrichment FastAPI server (port 8002)."""
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent  # themes/enrichment/ -> labs/
sys.path.insert(0, str(PROJECT_ROOT))
import config  # noqa: F401  — wires sys.path for themed modules

ENRICHMENT_ROOT = Path(__file__).parent
REST_API_DIR = ENRICHMENT_ROOT / "rest_api"

# Make every per-subtheme api/ + web/ package importable so the shell can
# resolve `from ner_router import router`, `from ner_bp import ...`, etc.
for p in [
    REST_API_DIR,
    ENRICHMENT_ROOT / "ner" / "api",
    ENRICHMENT_ROOT / "keywords" / "api",
    ENRICHMENT_ROOT / "ner" / "web",
    ENRICHMENT_ROOT / "keywords" / "web",
]:
    sys.path.insert(0, str(p))

os.chdir(REST_API_DIR)

if __name__ == "__main__":
    import uvicorn
    from rest_api import app

    print("Starting ElasticStack NLP Lab REST API (enrichment)...")
    print(f"  project root: {PROJECT_ROOT}")
    print(f"  url: http://localhost:8002")
    print(f"  docs: http://localhost:8002/docs")

    uvicorn.run(app, host="0.0.0.0", port=8002, reload=False, log_level="info")
