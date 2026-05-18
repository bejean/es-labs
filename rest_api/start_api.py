#!/usr/bin/env python3
"""
Direct startup script for the REST API from within the rest_api directory
This script handles path setup for module imports
"""
import sys
import os
from pathlib import Path

# Get the project root (parent of rest_api directory)
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Import configuration to set up paths
import config

# Now start the API
if __name__ == "__main__":
    from rest_api import app
    import uvicorn
    
    print("🚀 Starting ElasticStack NLP Lab REST API...")
    print(f"📁 Project root: {project_root}")
    print(f"🌐 API will be available at: http://localhost:8000")
    print(f"📚 Documentation: http://localhost:8000/docs")
    
    uvicorn.run(
        "rest_api:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )