#!/usr/bin/env python3
"""Convenience launcher that delegates to themes/enrichment/start_rest_api.py."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).parent.parent / "start_rest_api.py"), run_name="__main__")
