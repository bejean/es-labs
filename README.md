# ES Labs - Code et exemples pour articles elasticsearch
#### Dominique Béjean : dominique.bejean@eolya.fr


## Article : Elastic Open Crawler
https://www.eolya.fr/elastic-open-web-crawler/

## Article :Extraction d’entités nommées pour une indexation dans elasticsearch ou Solr
https://www.eolya.fr/extraction-dentites-nommees-pour-une-indexation-dans-elasticsearch-ou-solr/


## Common Commands

### Python Environment Setup
```bash
cd scripts/
pip install -r requirements.txt
```

### Running the Web Interface
```bash
cd scripts/
python app.py
# Access at http://localhost:5000
```

### Batch NER Processing
```bash
cd scripts/
# SpaCy processing
python crawler_post_process_ner.py --input ./data --mode spacy --model fr_core_news_lg

# Transformers processing  
python crawler_post_process_ner.py --input ./data --mode transformers --model Jean-Baptiste/camembert-ner --score_threshold 0.8

# Elasticsearch NER processing
python crawler_post_process_ner.py --input ./data --mode elasticsearch --model mymodel --url https://localhost:9200 --login user:pass

# Output to CSV instead of JSON
python crawler_post_process_ner.py --input ./data --mode spacy --model fr_core_news_lg --output_csv_file results.csv
```

### Elasticsearch Local Setup
```bash
cd elastic-start-local/
./start.sh  # Start Elasticsearch locally
./stop.sh   # Stop Elasticsearch
```

### Web Crawling
```bash
cd crawler/
./crawl.sh  # Run web crawling with predefined configurations
```

### Keywords Extraction
```bash
cd scripts/
# Test KeyBERT and KeyLLM implementations
python test_keybert_keyllm.py

# Using KeyBERT via factory pattern (programmatic usage)
from modules.nlp_keywords.factory import NlpKeywordsFactory
keybert_extractor = NlpKeywordsFactory.build("keybert", model="all-MiniLM-L6-v2", score_threshold=0.3)
keywords = keybert_extractor.get_keywords("Your text here")

# Using KeyLLM via factory pattern (requires LLM API access)
keyllm_extractor = NlpKeywordsFactory.build("keyllm", llm_model="gpt-3.5-turbo", fallback_model="all-MiniLM-L6-v2", score_threshold=0.3)
keywords = keyllm_extractor.get_keywords("Your text here")
```

## Entity Processing Logic

The base NER class (`base_nlp_ner.py`) includes sophisticated entity filtering:
- Filters out entities with special characters (quotes, punctuation)
- Requires at least one alphabetic character
- Maps various entity label formats to standardized labels (ORG, PER, LOC)
- Maintains case-insensitive deduplication

## Supported NER Models

### SpaCy Models
- `fr_core_news_sm/md/lg` - French models (small/medium/large)

### Transformers Models  
- `Jean-Baptiste/camembert-ner` - French BERT-based NER

### Flair Models
- `flair/ner-french` - French NER
- `flair/ner-english*` - Various English NER models

### Elasticsearch NER
- Custom models deployed in Elasticsearch clusters

## Supported Keywords Extraction Models

### KeyBERT Models
- `all-MiniLM-L6-v2` - Default lightweight multilingual model
- `distilbert-base-nli-mean-tokens` - DistilBERT-based model
- `all-mpnet-base-v2` - High-performance multilingual model
- Any HuggingFace transformer model compatible with sentence-transformers

### KeyLLM Models (LLM-Enhanced)
- `gpt-3.5-turbo` - OpenAI GPT-3.5 (default, requires API key)
- `gpt-4` - OpenAI GPT-4 (requires API key)
- `claude-3-sonnet` - Anthropic Claude (requires API key)
- Any OpenAI-compatible LLM endpoint
- **Fallback**: Automatically falls back to KeyBERT when LLM is unavailable

### TextRank and SpaCy Models
- Traditional TextRank algorithm implementation
- SpaCy-based keyword extraction using linguistic features

## Data Structure

- `data/` - Raw and processed data files
- `data/output/` - Crawled web content in JSON format
- `local-cached/` - Cached SpaCy processed files for performance
- `tests/ner/` - Test results comparing different NER models

## Testing

### Keywords Extraction Testing
```bash
cd scripts/
python test_keybert_keyllm.py
```

The test script (`scripts/test_keybert_keyllm.py`) provides:
- **Factory Pattern Testing**: Validates both KeyBERT and KeyLLM creation via factory
- **KeyBERT Functionality**: Tests traditional KeyBERT keyword extraction
- **KeyLLM Functionality**: Tests LLM-enhanced extraction with automatic fallback
- **Error Handling**: Validates graceful degradation when LLM APIs are unavailable
- **Warning System**: Tests warning message display for model loading issues

### NER Testing
- Test results comparing different NER models available in `tests/ner/`

## Docker Support

The project includes Docker configuration in `scripts/`:
- `Dockerfile` - Container setup
- `docker-compose.yml` - Service orchestration

## Related Articles

- Elastic Open Crawler: https://www.eolya.fr/elastic-open-web-crawler/
- NER for Elasticsearch/Solr: https://www.eolya.fr/extraction-dentites-nommees-pour-une-indexation-dans-elasticsearch-ou-solr/

## General instructions
- ignore .backup, .secrets, .vscode directories
- ignore data, output and tests directories
- ignore illustrations directory
- ignore local-cached directory
- Never mention anywhere and anytime the customer "CEA"
- scripts directory is where all code should be generated

## Online documentation
- Keyword Extraction Methods in NLP: https://www.geeksforgeeks.org/nlp/keyword-extraction-methods-in-nlp/
- keybert documentation : https://maartengr.github.io/KeyBERT/guides/quickstart.html
- keyllm documentation : https://maartengr.github.io/KeyBERT/guides/keyllm.html
