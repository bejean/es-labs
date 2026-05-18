#!/usr/bin/env python3
"""
Startup script for the REST API server
Handles path configuration and starts the FastAPI server
"""
import os
import sys
from pathlib import Path

# Add the project root to the path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Import configuration to set up paths
import config

# Add rest_api directory to Python path
rest_api_path = project_root / "rest_api"
sys.path.insert(0, str(rest_api_path))

# Change to the rest_api directory
os.chdir(rest_api_path)

# Start the REST API
if __name__ == "__main__":
    from rest_api import app
    import uvicorn
    
    print("🚀 Starting ElasticStack NLP Lab REST API...")
    print(f"📁 Project root: {project_root}")
    print(f"🌐 API will be available at: http://localhost:8000")
    print(f"📚 Documentation: http://localhost:8000/docs")
    
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        reload=False,  # Disable reload since we're running from a different directory
        log_level="info"
    )