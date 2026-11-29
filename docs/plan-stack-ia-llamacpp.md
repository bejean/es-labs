# Plan : stack IA réduite à llama.cpp (retrait d'ollama et de vLLM)

> Statut : **planifié, non commencé** (choix du 2026-11-30). Lancement
> différé à la demande de l'utilisateur. Ce document fait autorité sur ce
> nettoyage jusqu'à sa réalisation ; il sera alors retiré et son contenu
> réparti dans `ollama/README.md` (renommé) et le README.

## Contexte

La stack `ollama/` propose trois moteurs de génération qui ne tournent
jamais ensemble (profils compose `ollama`, `vllm`, `llamacpp`) :

- **llama.cpp** est le moteur retenu, déjà utilisé par le RAG
  (`LLM_BASE_URL=http://infer-host:8080/v1`, gemma-3-4b) ;
- **ollama** est une surcouche de llama.cpp (même moteur d'inférence) : le
  garder n'apporte rien ;
- **vLLM** est inutilisable sur les machines disponibles (poste à carte de
  8 Go, laumou RTX 5060 Ti 16 Go).

## Choix faits (2026-11-30)

- **Périmètre : stack et code RAG.** On retire ollama et vLLM de la stack
  *et* leur support dans le RAG. Restent llama.cpp et les API distantes
  (OpenAI, Gemini, Anthropic) déjà gérées par `rag.py`.
- **Dossier renommé `ollama/` → `llamacpp/`.**
- **Conservés** : `tei-embed`, `tei-rerank`, Open WebUI du profil llama.cpp,
  le mode tout-GPU (`LLAMACPP_TEI_GPU`), `push-to-remote` / `diff-remote`.
- **Hors changement** : les documents d'étude ou d'article qui comparent
  ces moteurs (`docs/extraction-intention-rag.md` §6,
  `docs/specs-architecture-rag-corporate.md`, tableaux de dimensionnement)
  restent tels quels ; ils décrivent des options de marché, pas la stack du
  labo.

## Étapes à réaliser

1. **Arrêter la stack avant tout renommage**, sur le poste et sur laumou
   (`make -C ollama down`). Le nom de projet compose est déduit du dossier :
   après renommage, `down` ne verrait plus les conteneurs lancés sous
   l'ancien nom. Les volumes ont un nom explicite (`eslabs-*`) : les caches
   GGUF et TEI sont conservés.
2. **Stack** (`ollama/`, futur `llamacpp/`) :
   - `docker-compose.yml` : retirer les services `ollama`, `ollama-pull`,
     `open-webui-ollama`, `vllm`, `open-webui-vllm`, et les volumes
     `ollama-models`, `open-webui-ollama-data`, `open-webui-vllm-data` ;
     profils `tei-embed` / `tei-rerank` réduits à `[llamacpp]` ;
   - `Makefile` : retirer les cibles `ollama-*` et `vllm-*` (dont
     `vllm-cuda-check`, `vllm-assert-config`), et les profils ollama/vllm de
     `down` / `reset` ;
   - `scripts/start-vllm.sh` : supprimé ;
   - `.env.example` : retirer `OLLAMA_*` (image, port, modèles, parallélisme)
     et `VLLM_*` ;
   - renommer `OLLAMA_HOST` / `OLLAMA_USER` / `OLLAMA_DEST` (cible distante
     de `push-to-remote`) en `REMOTE_HOST` / `REMOTE_USER` / `REMOTE_DEST`,
     chemin distant `~/llamacpp`.
3. **Renommage du dossier** `ollama/` → `llamacpp/` (`git mv`) et des
   références : `make -C ollama`, rappels `OLLAMA_UP_REMINDER` /
   `OLLAMA_DOWN_REMINDER` du Makefile racine, commentaires de
   `docker-compose.yml` racine, `.env.example` racine,
   `scripts/probe-chat-template.sh`, et les docs qui citent le chemin
   (README, `MEMO.md`, `spec-embedding-externe-llamacpp.md`,
   `specs-plan-prototype-blog-search.md`, `specs-search-multi-backend.md`,
   `search-proxy-ecarts-moteurs.md`, `journal-etude-comparative.md`).
   Sur laumou : `mv ~/ollama ~/llamacpp`, le `.env` distant restant en place.
4. **Code RAG** (`themes/semantic_search/`) :
   - `rest_api/rag.py` : retirer le fournisseur Ollama (`OLLAMA_SERVERS`,
     `ollama_servers`, `discover_ollama_models` via `/api/tags`, modèles
     `ollama:…`, dimensionnement `num_ctx`) et vLLM (`VLLM_SERVERS`,
     `vllm_servers`, `discover_vllm_models`) ; garder `_parse_servers` et
     `discover_openai_models` pour llama.cpp ;
   - le serveur « Défaut (env) », aujourd'hui une racine Ollama déduite de
     `LLM_BASE_URL`, devient un serveur OpenAI-compatible (llama.cpp) ;
   - `rest_api/search_router.py`, `rest_api/rag_config.py`,
     `resources/rag_config.yaml` (profils de modèles), templates
     `web/templates/_rag_options.html` et `_rag_shared.js.html` (libellés et
     types de serveur) ;
   - `docker-compose.yml` racine (`search_api`) : retirer `OLLAMA_SERVERS`,
     `VLLM_SERVERS` ; `.env.example` racine : idem, exemple `LLM_*` sur
     llama.cpp.
5. **Vérifications** : `make -C llamacpp llamacpp-up` (poste et laumou),
   `embed-check`, `/v1/models` sur 8080 ; RAG depuis la page `/` et depuis
   `/compare` (liste des serveurs et modèles, génération) ; pas de
   régression des endpoints `/api/rag*`.
6. **Documentation**, dans le même lot de modifications : README (stack IA,
   ports 11434 et 8000 retirés, schéma mermaid), `llamacpp/README.md`
   (tableau des cibles), `API_DOCUMENTATION.md`, statut du prototype blog,
   journal (`journal-etude-comparative.md`, entrée infra), et retrait de ce
   plan.
7. **Nettoyage manuel laissé à l'utilisateur** (suppression de données) :
   volumes `eslabs-ollama-models`, `eslabs-open-webui-ollama-data`,
   `eslabs-open-webui-vllm-data` sur chaque machine, et les variables
   `OLLAMA_*` / `VLLM_*` des `.env` locaux.
