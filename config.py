"""
Configuration file for ElasticStack NLP Lab project
Handles path setup for the thematic project structure (themes/<family>/<sub>/modules + shared/).
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent

THEMES_DIR = PROJECT_ROOT / "themes"
SHARED_DIR = PROJECT_ROOT / "shared"

# themes/<family>/<sub>/modules — enrichment subthemes (ner, keywords, ...)
for module_dir in sorted(THEMES_DIR.glob("*/*/modules")):
    p = str(module_dir)
    if p not in sys.path:
        sys.path.insert(0, p)

# themes/<family>/modules — single-level families (semantic_search, ...)
for module_dir in sorted(THEMES_DIR.glob("*/modules")):
    p = str(module_dir)
    if p not in sys.path:
        sys.path.insert(0, p)

# shared/ — theme-agnostic helpers (shared.helpers, shared.post_process, ...)
if str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

DATA_DIR = PROJECT_ROOT / "data"
