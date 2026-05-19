"""Flask shell for the semantic_search comparison UI."""
from flask import Flask

from themes.semantic_search.web.search_bp import search_bp


app = Flask(__name__)
app.register_blueprint(search_bp)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)
