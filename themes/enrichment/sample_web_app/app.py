"""Flask shell for the *enrichment* family — registers the NER and Keywords blueprints."""
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]  # labs/
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
import config  # noqa: F401  — side-effects: wires sys.path for themed modules

_ENRICHMENT_ROOT = _PROJECT_ROOT / "themes" / "enrichment"
sys.path.insert(0, str(_ENRICHMENT_ROOT / "ner" / "web"))
sys.path.insert(0, str(_ENRICHMENT_ROOT / "keywords" / "web"))

from flask import Flask, jsonify, redirect, url_for

from ner_bp import OPTIONS as NER_OPTIONS, clear_cache as _ner_clear_cache, ner_bp
from keywords_bp import OPTIONS as KEYWORDS_OPTIONS, clear_cache as _kw_clear_cache, keywords_bp


app = Flask(__name__)
app.register_blueprint(ner_bp)
app.register_blueprint(keywords_bp)

PROCESSING_OPTIONS = {
    "ner": NER_OPTIONS,
    "keyword": KEYWORDS_OPTIONS,
}


@app.route("/")
def home():
    return redirect(url_for("ner.ner_view"))


@app.route("/clear_cache", methods=["POST"])
def clear_cache():
    _ner_clear_cache()
    _kw_clear_cache()
    return jsonify({"status": "success", "message": "Cache cleared successfully"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
