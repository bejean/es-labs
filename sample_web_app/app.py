from flask import Flask, render_template, request, jsonify
import traceback

app = Flask(__name__)

# Common options and configurations for both NER and Keyword Extraction
PROCESSING_OPTIONS = {
    'ner': {
        'title': 'NER Processing',
        'main_options': [
            {'value': 'spacy', 'label': 'SpaCy NER'},
            {'value': 'transformers', 'label': 'Transformers NER'},
            {'value': 'flair', 'label': 'Flair NER'},
        ],
        'sub_options': {
            'spacy': [
                {'value': 'fr_core_news_sm', 'label': 'Small French model (fr_core_news_sm)'},
                {'value': 'fr_core_news_md', 'label': 'Medium French model (fr_core_news_md)'},
                {'value': 'fr_core_news_lg', 'label': 'Large French model (fr_core_news_lg)'},
            ],
            'transformers': [
                {'value': 'Jean-Baptiste/camembert-ner', 'label': 'Jean-Baptiste/camembert-ner'},
            ],
            'flair': [
                {'value': 'flair/ner-french', 'label': 'French (flair/ner-french)'},
                {'value': 'flair/ner-english', 'label': 'English (flair/ner-english)'},
                {'value': 'flair/ner-english-large', 'label': 'English Large (flair/ner-english-large)'},
                {'value': 'flair/ner-english-fast', 'label': 'English Fast (flair/ner-english-fast)'},
                {'value': 'flair/ner-multi', 'label': 'English Fast (flair/ner-multi)'},
                {'value': 'flair/ner-multi-fast', 'label': 'Multi Fast (flair/ner-multi-fast)'},
            ]
        }
    },
    'keyword': {
        'title': 'Keyword Extraction',
        'main_options': [
            {'value': 'keybert', 'label': 'KeyBERT'},
            {'value': 'textrank', 'label': 'TextRank'},
            {'value': 'spacy', 'label': 'spaCy POS'},
        ],
        'sub_options': {
            'keybert': [
                {'value': 'distilbert-base-nli-mean-tokens', 'label': 'DistilBERT (default)'},
                {'value': 'sentence-transformers/all-MiniLM-L6-v2', 'label': 'MiniLM-L6-v2'},
                {'value': 'paraphrase-MiniLM-L3-v2', 'label': 'Paraphrase MiniLM-L3'},
            ],
            'textrank': [
                {'value': 'en_core_web_sm', 'label': 'English Small (en_core_web_sm)'},
                {'value': 'en_core_web_md', 'label': 'English Medium (en_core_web_md)'},
                {'value': 'fr_core_news_sm', 'label': 'French Small (fr_core_news_sm)'},
                {'value': 'fr_core_news_md', 'label': 'French Medium (fr_core_news_md)'},
            ],
            'spacy': [
                {'value': 'en_core_web_sm', 'label': 'English Small (en_core_web_sm)'},
                {'value': 'en_core_web_md', 'label': 'English Medium (en_core_web_md)'},
                {'value': 'fr_core_news_sm', 'label': 'French Small (fr_core_news_sm)'},
                {'value': 'fr_core_news_md', 'label': 'French Medium (fr_core_news_md)'},
            ]
        }
    }
}

@app.route('/get_process_config/<process_type>')
def get_process_config(process_type):
    config = PROCESSING_OPTIONS.get(process_type, {})
    return jsonify(config)

@app.route('/get_sub_options/<process_type>/<main_option>')
def get_sub_options(process_type, main_option):
    config = PROCESSING_OPTIONS.get(process_type, {})
    sub_options = config.get('sub_options', {}).get(main_option, [])
    return jsonify(sub_options)

# Cache for loaded NLP models to avoid reloading
_nlp_cache = {}

def process_ner(ner_mode, ner_model, text):
    """
    Process text with NER using the specified mode and model
    """
    try:
        # Lazy import - only load when needed
        import sys
        sys.path.append('..')
        import config  # This sets up the paths
        from nlp_ner import NlpNerFactory
        
        # Check cache first
        cache_key = f"{ner_mode}_{ner_model}"
        if cache_key not in _nlp_cache:
            print(f"Loading NER model: {ner_mode} - {ner_model}")
            # Build NER processor based on mode
            if ner_mode == 'spacy':
                _nlp_cache[cache_key] = NlpNerFactory.build("spacy", model=ner_model)
            elif ner_mode == 'transformers':
                _nlp_cache[cache_key] = NlpNerFactory.build("transformers", model=ner_model)
            elif ner_mode == 'flair':
                _nlp_cache[cache_key] = NlpNerFactory.build("flair", model=ner_model)
            else:
                raise ValueError(f"Unsupported NER mode: {ner_mode}")
        else:
            print(f"Using cached NER model: {ner_mode} - {ner_model}")
        
        nlp = _nlp_cache[cache_key]
        
        # Extract entities
        entities = nlp.get_entities(text)
        
        # Format results for display
        result = {
            'mode': ner_mode,
            'model': ner_model,
            'text': text,
            'entities': entities,
            'total_entities': sum(len(entity_list) for entity_list in entities.values()) if entities else 0
        }
        
        return result
        
    except Exception as e:
        raise Exception(f"NER Processing failed: {str(e)}")

def process_keywords(keywords_mode, keywords_model, text, score_threshold=None):
    """
    Process text with keyword extraction using the specified mode and model
    """
    try:
        # Lazy import - only load when needed
        import sys
        sys.path.append('..')
        import config  # This sets up the paths
        from nlp_keywords import NlpKeywordsFactory
        
        # Check cache first
        cache_key = f"kw_{keywords_mode}_{keywords_model}"
        if cache_key not in _nlp_cache:
            print(f"Loading keywords model: {keywords_mode} - {keywords_model}")
            # Build keywords processor based on mode
            kwargs = {"model": keywords_model}
            if score_threshold is not None:
                kwargs["score_threshold"] = score_threshold
            _nlp_cache[cache_key] = NlpKeywordsFactory.build(keywords_mode, **kwargs)
        else:
            print(f"Using cached keywords model: {keywords_mode} - {keywords_model}")
        
        nlp = _nlp_cache[cache_key]
        
        # Extract keywords
        keywords = nlp.get_keywords(text)
        
        # Check for warning message (KeyBERT specific)
        warning_message = getattr(nlp, 'warning_message', None)
        
        # Format results for display
        result = {
            'mode': keywords_mode,
            'model': keywords_model,
            'text': text,
            'keywords': keywords,
            'total_keywords': len(keywords) if keywords else 0,
            'warning_message': warning_message
        }
        
        return result
        
    except Exception as e:
        raise Exception(f"Keywords Processing failed: {str(e)}")

def clear_nlp_cache():
    """Clear the NLP model cache to free memory"""
    global _nlp_cache
    _nlp_cache.clear()
    print("NLP model cache cleared")

@app.route('/clear_cache', methods=['POST'])
def clear_cache():
    """API endpoint to clear the NLP cache"""
    clear_nlp_cache()
    return jsonify({"status": "success", "message": "Cache cleared successfully"})

@app.route('/', methods=['GET', 'POST'])
@app.route('/<process_type>', methods=['GET', 'POST'])
def index(process_type='ner'):
    if process_type not in PROCESSING_OPTIONS:
        process_type = 'ner'
    
    # Get the configuration for the current process type
    config = PROCESSING_OPTIONS[process_type]
    
    if request.method == 'POST':
        # Get form data
        text_input = request.form.get('text_input', '')
        main_option = request.form.get('main_option', '')
        sub_option = request.form.get('sub_option', '')

        print(f"Processing type: {process_type}")
        print(f"Received text: {text_input}")
        print(f"Selected main option: {main_option}")
        print(f"Selected sub-option: {sub_option}")

        # Process based on the process type
        results = None
        error_message = None
        
        if process_type == 'ner' and text_input.strip():
            try:
                results = process_ner(main_option, sub_option, text_input)
            except Exception as e:
                error_message = f"Error processing NER: {str(e)}"
                print(f"NER Error: {e}")
                traceback.print_exc()
        
        elif process_type == 'keyword' and text_input.strip():
            try:
                # Get optional score threshold from form
                score_threshold = request.form.get('score_threshold')
                if score_threshold:
                    score_threshold = float(score_threshold)
                else:
                    score_threshold = None
                
                results = process_keywords(main_option, sub_option, text_input, score_threshold)
            except Exception as e:
                error_message = f"Error processing Keywords: {str(e)}"
                print(f"Keywords Error: {e}")
                traceback.print_exc()
        
        return render_template('index.html',
                             process_type=process_type,
                             process_types=PROCESSING_OPTIONS,
                             options=config['main_options'],
                             text_value=text_input,
                             selected_main=main_option,
                             selected_sub=sub_option,
                             results=results,
                             error_message=error_message)
    
    # For GET request, show the form
    return render_template('index.html',
                         process_type=process_type,
                         process_types=PROCESSING_OPTIONS,
                         options=config['main_options'],
                         text_value='',
                         selected_main='',
                         selected_sub='')

if __name__ == '__main__':
    # Create the templates directory if it doesn't exist
    import os
    os.makedirs('templates', exist_ok=True)
    
    app.run(host='0.0.0.0', port=5000, debug=True)
