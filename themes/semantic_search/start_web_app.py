#!/usr/bin/env python3
"""Stub entry-point for the semantic_search Flask app (port 5001)."""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
import config  # noqa: F401  — wires sys.path

sys.path.insert(0, str(Path(__file__).parent / "sample_web_app"))

if __name__ == "__main__":
    from app import app
    app.run(host="0.0.0.0", port=5001, debug=True)
