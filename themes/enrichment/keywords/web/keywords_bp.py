import traceback
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

_TEMPLATES = str(Path(__file__).parent / "templates")

keywords_bp = Blueprint(
    "keywords",
    __name__,
    template_folder=_TEMPLATES,
)

OPTIONS = {
    "title": "Keyword Extraction",
    "main_options": [
        {"value": "keybert", "label": "KeyBERT"},
        {"value": "textrank", "label": "TextRank"},
        {"value": "spacy", "label": "spaCy POS"},
    ],
    "sub_options": {
        "keybert": [
            {"value": "distilbert-base-nli-mean-tokens", "label": "DistilBERT (default)"},
            {"value": "sentence-transformers/all-MiniLM-L6-v2", "label": "MiniLM-L6-v2"},
            {"value": "paraphrase-MiniLM-L3-v2", "label": "Paraphrase MiniLM-L3"},
        ],
        "textrank": [
            {"value": "en_core_web_sm", "label": "English Small (en_core_web_sm)"},
            {"value": "en_core_web_md", "label": "English Medium (en_core_web_md)"},
            {"value": "fr_core_news_sm", "label": "French Small (fr_core_news_sm)"},
            {"value": "fr_core_news_md", "label": "French Medium (fr_core_news_md)"},
        ],
        "spacy": [
            {"value": "en_core_web_sm", "label": "English Small (en_core_web_sm)"},
            {"value": "en_core_web_md", "label": "English Medium (en_core_web_md)"},
            {"value": "fr_core_news_sm", "label": "French Small (fr_core_news_sm)"},
            {"value": "fr_core_news_md", "label": "French Medium (fr_core_news_md)"},
        ],
    },
}

_nlp_cache = {}


def process_keywords(keywords_mode, keywords_model, text, score_threshold=None):
    """Run keyword extraction over ``text`` using cached extractors."""
    from nlp_keywords import NlpKeywordsFactory

    cache_key = f"kw_{keywords_mode}_{keywords_model}"
    if cache_key not in _nlp_cache:
        print(f"Loading keywords model: {keywords_mode} - {keywords_model}")
        kwargs = {"model": keywords_model}
        if score_threshold is not None:
            kwargs["score_threshold"] = score_threshold
        _nlp_cache[cache_key] = NlpKeywordsFactory.build(keywords_mode, **kwargs)
    else:
        print(f"Using cached keywords model: {keywords_mode} - {keywords_model}")

    nlp = _nlp_cache[cache_key]
    keywords = nlp.get_keywords(text)
    warning_message = getattr(nlp, "warning_message", None)

    return {
        "mode": keywords_mode,
        "model": keywords_model,
        "text": text,
        "keywords": keywords,
        "total_keywords": len(keywords) if keywords else 0,
        "warning_message": warning_message,
    }


def clear_cache():
    _nlp_cache.clear()


@keywords_bp.route("/keyword", methods=["GET", "POST"])
def keyword_view():
    if request.method == "POST":
        text_input = request.form.get("text_input", "")
        main_option = request.form.get("main_option", "")
        sub_option = request.form.get("sub_option", "")
        score_threshold = request.form.get("score_threshold")
        score_threshold = float(score_threshold) if score_threshold else None

        results = None
        error_message = None
        if text_input.strip():
            try:
                results = process_keywords(main_option, sub_option, text_input, score_threshold)
            except Exception as e:
                error_message = f"Error processing Keywords: {e}"
                traceback.print_exc()

        return render_template(
            "keywords/index.html",
            process_type="keyword",
            title=OPTIONS["title"],
            options=OPTIONS["main_options"],
            text_value=text_input,
            selected_main=main_option,
            selected_sub=sub_option,
            results=results,
            error_message=error_message,
        )

    return render_template(
        "keywords/index.html",
        process_type="keyword",
        title=OPTIONS["title"],
        options=OPTIONS["main_options"],
        text_value="",
        selected_main="",
        selected_sub="",
    )


@keywords_bp.route("/get_process_config/keyword")
def get_process_config():
    return jsonify({"title": OPTIONS["title"], "main_options": OPTIONS["main_options"]})


@keywords_bp.route("/get_sub_options/keyword/<main_option>")
def get_sub_options(main_option):
    return jsonify(OPTIONS["sub_options"].get(main_option, []))
