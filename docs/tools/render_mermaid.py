"""Rend en PNG les blocs Mermaid d'un document Markdown (cible `make docs-schemas`).

Chaque bloc à rendre est précédé, dans le document, d'un marqueur :

    <!-- mermaid-png: illustrations/nom.png -->

Le chemin est relatif au document. Le premier bloc ```mermaid qui suit le
marqueur est rendu dans ce fichier par mermaid-cli (`mmdc`), qui pilote
Chromium. Le source Mermaid du document fait foi : l'image n'est qu'un rendu
figé, identique quel que soit l'outil de lecture (navigateur, GitHub, IDE).

Usage : python3 docs/tools/render_mermaid.py docs/search-multi-backend-schemas.md
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MARKER = re.compile(r"<!-- mermaid-png: (\S+) -->\n[\s\S]*?```mermaid\n([\s\S]*?)```")
CHROMIUM = os.environ.get("PUPPETEER_EXECUTABLE_PATH") or shutil.which("chromium") or ""


def main(doc: str) -> int:
    if not shutil.which("mmdc"):
        print("ERREUR : mmdc (mermaid-cli) introuvable ; l'installer avec Chromium.", file=sys.stderr)
        return 1
    path = Path(doc)
    blocks = MARKER.findall(path.read_text(encoding="utf-8"))
    if not blocks:
        print(f"ERREUR : aucun marqueur « mermaid-png » dans {doc}.", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp, "puppeteer.json")
        # --no-sandbox : Chromium tourne dans un conteneur sans privilèges.
        puppeteer = {"args": ["--no-sandbox", "--disable-gpu"]}
        if CHROMIUM:
            puppeteer["executablePath"] = CHROMIUM
        config.write_text(json.dumps(puppeteer))
        for out, source in blocks:
            target = path.parent / out
            target.parent.mkdir(parents=True, exist_ok=True)
            src = Path(tmp, "schema.mmd")
            src.write_text(source, encoding="utf-8")
            subprocess.run(["mmdc", "-q", "-p", str(config), "-i", str(src), "-o", str(target),
                            "-s", "2", "-b", "white"], check=True)
            print(f"  {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "docs/search-multi-backend-schemas.md"))
