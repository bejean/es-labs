#!/usr/bin/env python3
"""Stub entry-point for the semantic_search FastAPI app (port 8001)."""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
import config  # noqa: F401  — wires sys.path

sys.path.insert(0, str(Path(__file__).parent / "rest_api"))

if __name__ == "__main__":
    import uvicorn
    from rest_api import app
    uvicorn.run(app, host="0.0.0.0", port=8001, log_level="info")
