"""
Configuration file for ElasticStack NLP Lab project
Handles path setup for the refactored project structure
"""
import os
import sys
from pathlib import Path

# Get the project root directory (labs/)
PROJECT_ROOT = Path(__file__).parent

# Add modules directory to Python path
MODULES_PATH = PROJECT_ROOT / "modules"
if str(MODULES_PATH) not in sys.path:
    sys.path.insert(0, str(MODULES_PATH))

# Add sample_web_app directory to Python path  
SAMPLE_WEB_APP_PATH = PROJECT_ROOT / "sample_web_app"
if str(SAMPLE_WEB_APP_PATH) not in sys.path:
    sys.path.insert(0, str(SAMPLE_WEB_APP_PATH))

# Directory paths
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
REST_API_DIR = PROJECT_ROOT / "rest_api"
DATA_DIR = PROJECT_ROOT / "data"
TESTS_DIR = PROJECT_ROOT / "tests"

# Ensure all paths exist
for directory in [MODULES_PATH, SAMPLE_WEB_APP_PATH, SCRIPTS_DIR, REST_API_DIR]:
    directory.mkdir(exist_ok=True)