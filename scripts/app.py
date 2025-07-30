from flask import Flask, render_template, request, jsonify
from nlp_ner import NlpNerFactory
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
            {'value': 'method1', 'label': 'TF-IDF'},
            {'value': 'method2', 'label': 'YAKE!'},
            {'value': 'method3', 'label': 'KeyBERT'},
        ],
        'sub_options': {
            'method1': [
                {'value': 'tfidf_basic', 'label': 'Basic TF-IDF'},
                {'value': 'tfidf_ngram', 'label': 'N-gram TF-IDF'},
            ],
            'method2': [
                {'value': 'yake_basic', 'label': 'Basic YAKE!'},
                {'value': 'yake_custom', 'label': 'Custom YAKE!'},
            ],
            'method3': [
                {'value': 'keybert_basic', 'label': 'Basic KeyBERT'},
                {'value': 'keybert_mmr', 'label': 'KeyBERT with MMR'},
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

def process_ner(ner_mode, ner_model, text):
    """
    Process text with NER using the specified mode and model
    """
    try:
        # Build NER processor based on mode
        if ner_mode == 'spacy':
            nlp = NlpNerFactory.build("spacy", model=ner_model)
        elif ner_mode == 'transformers':
            nlp = NlpNerFactory.build("transformers", model=ner_model)
        elif ner_mode == 'flair':
            nlp = NlpNerFactory.build("flair", model=ner_model)
        else:
            raise ValueError(f"Unsupported NER mode: {ner_mode}")
        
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

        # Process NER if the process type is 'ner'
        results = None
        error_message = None
        
        if process_type == 'ner' and text_input.strip():
            try:
                results = process_ner(main_option, sub_option, text_input)
            except Exception as e:
                error_message = f"Error processing NER: {str(e)}"
                print(f"NER Error: {e}")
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
