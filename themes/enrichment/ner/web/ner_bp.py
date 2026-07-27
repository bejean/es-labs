import traceback
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

_TEMPLATES = str(Path(__file__).parent / "templates")

ner_bp = Blueprint(
    "ner",
    __name__,
    template_folder=_TEMPLATES,
)

OPTIONS = {
    "title": "NER Processing",
    "main_options": [
        {"value": "spacy", "label": "SpaCy NER"},
        {"value": "transformers", "label": "Transformers NER"},
        {"value": "flair", "label": "Flair NER"},
    ],
    "sub_options": {
        "spacy": [
            {"value": "fr_core_news_sm", "label": "Small French model (fr_core_news_sm)"},
            {"value": "fr_core_news_md", "label": "Medium French model (fr_core_news_md)"},
            {"value": "fr_core_news_lg", "label": "Large French model (fr_core_news_lg)"},
        ],
        "transformers": [
            {"value": "Jean-Baptiste/camembert-ner", "label": "Jean-Baptiste/camembert-ner"},
        ],
        "flair": [
            {"value": "flair/ner-french", "label": "French (flair/ner-french)"},
            {"value": "flair/ner-english", "label": "English (flair/ner-english)"},
            {"value": "flair/ner-english-large", "label": "English Large (flair/ner-english-large)"},
            {"value": "flair/ner-english-fast", "label": "English Fast (flair/ner-english-fast)"},
            {"value": "flair/ner-multi", "label": "English Fast (flair/ner-multi)"},
            {"value": "flair/ner-multi-fast", "label": "Multi Fast (flair/ner-multi-fast)"},
        ],
    },
}

_nlp_cache = {}


def process_ner(ner_mode, ner_model, text):
    """Run NER over ``text`` using cached models keyed by mode+model."""
    from nlp_ner import NlpNerFactory

    cache_key = f"{ner_mode}_{ner_model}"
    if cache_key not in _nlp_cache:
        print(f"Loading NER model: {ner_mode} - {ner_model}")
        if ner_mode == "spacy":
            _nlp_cache[cache_key] = NlpNerFactory.build("spacy", model=ner_model)
        elif ner_mode == "transformers":
            _nlp_cache[cache_key] = NlpNerFactory.build("transformers", model=ner_model)
        elif ner_mode == "flair":
            _nlp_cache[cache_key] = NlpNerFactory.build("flair", model=ner_model)
        else:
            raise ValueError(f"Unsupported NER mode: {ner_mode}")
    else:
        print(f"Using cached NER model: {ner_mode} - {ner_model}")

    nlp = _nlp_cache[cache_key]
    entities = nlp.get_entities(text)

    return {
        "mode": ner_mode,
        "model": ner_model,
        "text": text,
        "entities": entities,
        "total_entities": sum(len(v) for v in entities.values()) if entities else 0,
    }


def clear_cache():
    _nlp_cache.clear()


@ner_bp.route("/ner", methods=["GET", "POST"])
def ner_view():
    if request.method == "POST":
        text_input = request.form.get("text_input", "")
        main_option = request.form.get("main_option", "")
        sub_option = request.form.get("sub_option", "")

        results = None
        error_message = None
        if text_input.strip():
            try:
                results = process_ner(main_option, sub_option, text_input)
            except Exception as e:
                error_message = f"Error processing NER: {e}"
                traceback.print_exc()

        return render_template(
            "ner/index.html",
            process_type="ner",
            title=OPTIONS["title"],
            options=OPTIONS["main_options"],
            text_value=text_input,
            selected_main=main_option,
            selected_sub=sub_option,
            results=results,
            error_message=error_message,
        )

    return render_template(
        "ner/index.html",
        process_type="ner",
        title=OPTIONS["title"],
        options=OPTIONS["main_options"],
        text_value="",
        selected_main="",
        selected_sub="",
    )


@ner_bp.route("/get_process_config/ner")
def get_process_config():
    return jsonify({"title": OPTIONS["title"], "main_options": OPTIONS["main_options"]})


@ner_bp.route("/get_sub_options/ner/<main_option>")
def get_sub_options(main_option):
    return jsonify(OPTIONS["sub_options"].get(main_option, []))
