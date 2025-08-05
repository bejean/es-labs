# ElasticStack NLP Lab - Project Structure

This document outlines the refactored project structure for better organization and maintainability.

## 📁 Directory Structure

```
ElasticStack_ia/labs/
├── 📦 modules/                    # NLP processing modules
│   ├── __init__.py
│   ├── nlp_ner/                   # Named Entity Recognition
│   │   ├── __init__.py
│   │   ├── base_nlp_ner.py
│   │   ├── factory.py
│   │   ├── spacy.py
│   │   ├── transformers.py
│   │   ├── flair.py
│   │   ├── spacy_llm.py
│   │   ├── elasticsearch.py
│   │   └── nlp_ner.py
│   └── nlp_keywords/              # Keyword extraction
│       ├── __init__.py
│       ├── base_nlp_keywords.py
│       ├── factory.py
│       ├── keybert.py
│       ├── textrank.py
│       ├── spacy.py
│       └── nlp_keywords.py
│
├── 🚀 rest_api/                   # REST API implementation
│   ├── rest_api.py                # FastAPI application
│   ├── models.py                  # Pydantic models
│   ├── requirements.txt           # API dependencies
│   ├── requirements_minimal.txt   # Minimal dependencies
│   ├── API_DOCUMENTATION.md       # Complete API docs
│   ├── POSTMAN_SETUP.md          # Postman testing guide
│   ├── NLP_Lab_API.postman_collection.json
│   └── NLP_Lab_API.postman_environment.json
│
├── 🌐 sample_web_app/             # Flask web interface
│   ├── app.py                     # Flask application
│   └── templates/
│       └── index.html             # Web UI template
│
├── 🔧 scripts/                    # Processing scripts
│   ├── crawler_post_process.py
│   ├── crawler_post_process_ner.py
│   ├── crawler_post_process_keywords.py
│   ├── elasticsearch_indexer.py
│   ├── ner_extraction_quality.py
│   ├── install_requirements.sh
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── helpers/
│       ├── __init__.py
│       └── helpers.py
│
├── 📊 data/                       # Data files (preserved)
├── 🧪 tests/                      # Test files (preserved)
├── 🐳 crawler/                    # Web crawler (preserved)
├── 🔍 elasticsearch/              # ES configs (preserved)
├── 🖼️ illustrations/              # Images (preserved)
├── 💾 local-cached/               # Cache files (preserved)
│
├── ⚙️ config.py                   # Path configuration
├── 🚀 start_rest_api.py           # REST API startup script
├── 🌐 start_web_app.py            # Web app startup script
├── 📝 PROJECT_STRUCTURE.md        # This file
└── 📋 CLAUDE.local.md             # Project instructions
```

## 🎯 Quick Start Guide

### 1. Install Dependencies

```bash
# Install for REST API
cd rest_api/
pip install -r requirements.txt

# Or use the installation helper
scripts/install_requirements.sh
```

### 2. Start Applications

#### REST API Server
```bash
# From project root (recommended)
python start_rest_api.py

# Or directly
cd rest_api/
python rest_api.py
```
- **URL**: http://localhost:8000
- **Documentation**: http://localhost:8000/docs

#### Sample Web Application
```bash
# From project root (recommended)
python start_web_app.py

# Or directly
cd sample_web_app/
python app.py
```
- **URL**: http://localhost:5000

### 3. Run Processing Scripts

```bash
# NER processing
cd scripts/
python crawler_post_process_ner.py --input ../data --mode spacy --model fr_core_news_lg

# Keyword extraction
python crawler_post_process_keywords.py --input ../data --mode keybert --model distilbert-base-nli-mean-tokens
```

## 🏗️ Architecture Benefits

### ✅ **Separation of Concerns**
- **`/modules`**: Reusable NLP processing logic
- **`/rest_api`**: API-specific code and documentation
- **`/sample_web_app`**: Web interface implementation
- **`/scripts`**: Batch processing and utilities

### ✅ **Import Management**
- **`config.py`**: Centralized path configuration
- **Startup scripts**: Handle path setup automatically
- **Consistent imports**: All modules use the same import pattern

### ✅ **Development Workflow**
- **Independent development**: Each component can be developed separately
- **Easy testing**: Components can be tested in isolation
- **Clear dependencies**: Each directory has its own requirements

### ✅ **Deployment Flexibility**
- **Microservices**: REST API can be deployed independently
- **Modular containers**: Different Docker containers for each component
- **Scalability**: Components can be scaled independently

## 🛠️ Development Guidelines

### Adding New Modules

1. Create module in `/modules/` directory
2. Add `__init__.py` file
3. Follow existing pattern (base class + factory)
4. Update `config.py` if needed

### Adding New Scripts

1. Place in `/scripts/` directory
2. Add path setup: `import sys; sys.path.append('..'); import config`
3. Import modules: `from module_name import ClassName`

### Updating Import Paths

All components use this pattern:
```python
import sys
sys.path.append('..')  # or appropriate relative path
import config          # This sets up all paths
from module_name import ClassName
```

## 🧪 Testing the Structure

### Basic Functionality Test

```bash
# Test REST API
python start_rest_api.py &
curl http://localhost:8000/api/health

# Test Web App
python start_web_app.py &
curl http://localhost:5000

# Test NLP modules
cd scripts/
python -c "import config; from nlp_ner import NlpNerFactory; print('✅ NER module working')"
python -c "import config; from nlp_keywords import NlpKeywordsFactory; print('✅ Keywords module working')"
```

### Integration Test

```bash
# Test full NER pipeline
cd scripts/
echo '{"title": "Test", "content": "Apple Inc. was founded by Steve Jobs"}' > test.json
python crawler_post_process_ner.py --input . --mode spacy --model fr_core_news_lg
```

## 📝 Migration Notes

### What Changed
- **File locations**: All files moved to appropriate directories
- **Import paths**: Updated to use centralized configuration
- **Startup process**: New startup scripts for better path management
- **Documentation**: Updated to reflect new structure

### What Stayed the Same
- **Functionality**: All features work exactly the same
- **APIs**: REST API endpoints unchanged
- **Data formats**: Input/output formats preserved
- **Configuration**: NLP model configurations unchanged

### Backwards Compatibility
- **Old scripts**: Will need import path updates
- **Documentation**: Updated with new paths
- **Docker**: Dockerfile and docker-compose.yml moved to `/scripts`

## 🚀 Next Steps

1. **Test thoroughly**: Run all components to ensure everything works
2. **Update CI/CD**: Adjust build scripts for new structure
3. **Documentation**: Update any external documentation
4. **Training**: Brief team on new structure and workflows

---

**✅ Project successfully refactored for better maintainability and scalability!**