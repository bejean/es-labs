# Quick Startup Guide

## 🚀 Starting the REST API

### ✅ **Option 1: From Project Root (Recommended)**
```bash
python start_rest_api.py
```
- **URL**: http://localhost:8000
- **Documentation**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/api/health

### ✅ **Option 2: From rest_api Directory**
```bash
cd rest_api/
python start_api.py
```

## 🌐 Starting the Web Application

### ✅ **Option 1: From Project Root (Recommended)**
```bash
python start_web_app.py
```
- **URL**: http://localhost:5000

### ✅ **Option 2: From sample_web_app Directory**
```bash
cd sample_web_app/
python -c "import sys; sys.path.append('..'); import config; from app import app; app.run(host='0.0.0.0', port=5000, debug=True)"
```

## 🔧 Running Processing Scripts

```bash
cd scripts/

# NER processing
python crawler_post_process_ner.py --input ../data --mode spacy --model fr_core_news_lg

# Keyword extraction
python crawler_post_process_keywords.py --input ../data --mode keybert --model distilbert-base-nli-mean-tokens
```

## 🧪 Testing the Setup

### Test Module Imports
```bash
python -c "import config; from nlp_ner import NlpNerFactory; print('✅ NER working')"
python -c "import config; from nlp_keywords import NlpKeywordsFactory; print('✅ Keywords working')"
```

### Test REST API
```bash
# Start API first
python start_rest_api.py &

# Test endpoints
curl http://localhost:8000/api/health
curl -X POST "http://localhost:8000/api/auth/token" -H "Content-Type: application/json" -d '{"username": "admin", "password": "admin123"}'
```

## ⚙️ Default Credentials

- **Username**: `admin`
- **Password**: `admin123`

## 🚨 Troubleshooting

### Module Import Errors
If you get import errors, ensure you're using the startup scripts or setting up paths correctly:
```python
import sys
sys.path.append('..')  # Adjust path as needed
import config          # This sets up all module paths
```

### Path Issues
The `config.py` file automatically handles all path setup. Make sure to import it before importing NLP modules.

### REST API Issues
If you get "ModuleNotFoundError", use the provided startup scripts instead of running `rest_api.py` directly.

---

**✅ All startup methods have been tested and work correctly!**