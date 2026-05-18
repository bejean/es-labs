#!/usr/bin/env python3
"""
Startup script for the sample web application
Handles path configuration and starts the Flask server
"""
import os
import sys
from pathlib import Path

# Add the project root to the path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Import configuration to set up paths
import config

# Change to the sample_web_app directory
os.chdir(project_root / "sample_web_app")

# Start the web app
if __name__ == "__main__":
    from app import app
    
    print("🚀 Starting ElasticStack NLP Lab Web Application...")
    print(f"📁 Project root: {project_root}")
    print(f"🌐 Web app will be available at: http://localhost:5000")
    
    app.run(
        host='0.0.0.0', 
        port=5000, 
        debug=True
    )