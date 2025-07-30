from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

# Common options and configurations for both NER and Keyword Extraction
PROCESSING_OPTIONS = {
    'ner': {
        'title': 'NER Processing',
        'main_options': [
            {'value': 'model1', 'label': 'SpaCy NER'},
            {'value': 'model2', 'label': 'BERT NER'},
            {'value': 'model3', 'label': 'Flair NER'},
        ],
        'sub_options': {
            'model1': [
                {'value': 'en_core_web_sm', 'label': 'Small (en_core_web_sm)'},
                {'value': 'en_core_web_md', 'label': 'Medium (en_core_web_md)'},
                {'value': 'en_core_web_lg', 'label': 'Large (en_core_web_lg)'},
            ],
            'model2': [
                {'value': 'dslim/bert-base-NER', 'label': 'BERT Base'},
                {'value': 'dslim/bert-large-NER', 'label': 'BERT Large'},
            ],
            'model3': [
                {'value': 'flair/ner-english', 'label': 'English (flair/ner-english)'},
                {'value': 'flair/ner-english-large', 'label': 'English Large (flair/ner-english-large)'},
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
        
        # Process the form data based on the process type
        print(f"Processing type: {process_type}")
        print(f"Received text: {text_input}")
        print(f"Selected main option: {main_option}")
        print(f"Selected sub-option: {sub_option}")
        
        # Here you would typically process the text with the selected options
        # For now, we'll just show the form again with the submitted values
        return render_template('index.html',
                             process_type=process_type,
                             process_types=PROCESSING_OPTIONS,
                             options=config['main_options'],
                             text_value=text_input,
                             selected_main=main_option,
                             selected_sub=sub_option)
    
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
