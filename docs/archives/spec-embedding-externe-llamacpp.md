# Spécification — Service d'embedding llama.cpp dédié + intégration `semantic_text` externe

**Statut :** draft à valider par l'agent (plan + questions attendus avant implémentation)
> **Note (2026-11-30)** : la stack « ollama » citée ici est devenue `llamacpp/`
> et ne contient plus que llama.cpp (ollama et vLLM retirés) ; l'embedding
> est servi par TEI (`tei-embed`). Voir `llamacpp/README.md`.

**Périmètre :** infrastructure (docker-compose stack « ollama ») + configuration Elasticsearch (inference endpoint, component template, index template).
**Hors périmètre :** exploitation côté interface de recherche et pipeline de génération RAG (traitée ultérieurement).

---

## 1. Contexte

La stack `ollama` du projet lance, via profils docker-compose nommés (`ollama`, `vllm`, `llamacpp`), un moteur d'inférence de **génération** au choix, chacun avec son Open-WebUI. L'embedding pour la recherche sémantique est aujourd'hui calculé **dans Elasticsearch** sur les nœuds ML (CPU) : modèle intégré `.multilingual-e5-small` (endpoint `e5-multi`, index `crawl-semantic-*`) et BGE-M3 importé par Eland (`baai__bge-m3`, endpoint `bge-m3`, index `crawl-semantic-m3-*`). Ce mode sature le CPU du nœud et ne permet pas de servir un modèle plus lourd.

Objectif : **sortir le calcul d'embedding du nœud Elasticsearch** vers un service `llama-server` dédié (mode embedding), exposé en endpoint OpenAI-compatible, et laisser Elasticsearch l'appeler via l'**Open Inference API** (service type `openai`, disponible depuis ES 8.14). Elasticsearch ne charge plus aucun modèle d'embedding : il stocke et recherche les `dense_vector` produits par `semantic_text`.

Premier modèle cible : **BGE-M3** (`BAAI/bge-m3`), au format GGUF.

---

## 2. Objectifs

1. Ajouter à la stack `ollama` un service `llama-server` **dédié à l'embedding**, distinct du service de génération, paramétrable en modèle et en placement CPU/GPU.
2. Créer la configuration Elasticsearch permettant de déclarer des index `semantic_text` dont l'embedding est délégué à ce service externe :
   - un **inference endpoint** ES pointant sur le service llama.cpp ;
   - un **component template** définissant le champ `semantic_text` (+ champ `text` pour BM25/hybride) et les options d'index (chunking, quantification) ;
   - un **index template** appliquant le component template à un pattern d'index.
3. Rendre l'ensemble **idempotent et reproductible** (bootstrap scripté), et **agnostique au backend de génération** actif.

---

## 3. Décisions de conception (à confirmer/challenger par l'agent)

| # | Décision proposée | Justification | À challenger |
|---|---|---|---|
| D1 | Service embedding **indépendant des profils** de génération (toujours up, ou présent dans les 3 profils) | L'embedding est requis quel que soit le backend de génération (llama.cpp/vLLM/ollama). Le lier à un seul profil casserait la recherche dès qu'on change de backend. | Faut-il un profil dédié `embed` activable séparément ? |
| D2 | Embedding sur **CPU en dev (8 Go)**, **GPU en test (16 Go)** — placement piloté par variable d'env (`EMBED_NGL`) | Sur 8 Go, le GPU est réservé à la génération (Gemma 4B). BGE-M3 query-time sur CPU = quelques dizaines de ms, négligeable. Sur 16 Go, marge suffisante pour GPU. | Confirmer le mode d'exécution réel par environnement. |
| D3 | Modèle **BGE-M3 GGUF Q8_0** (fichier unique, ~600 Mo) | Pour un modèle d'embedding, la quantification agressive dégrade le retrieval ; Q8_0 quasi-lossless et fichier minuscule. Pas de split GGUF → le téléchargement curl du projet fonctionne sans le bug des fichiers splittés. | fp16 plutôt que Q8_0 ? |
| D4 | Pooling **CLS** + normalisation L2 (`--pooling cls --embd-normalize 2`) | BGE-M3 est entraîné avec pooling CLS. Pooling `mean` (celui d'e5) produirait des vecteurs cohérents mais **incomparables** → retrieval dégradé silencieusement. | Point critique, non négociable pour BGE-M3. |
| D5 | Intégration via `semantic_text` (montage A), pas `dense_vector` brut | BGE-M3 est **symétrique** (aucun préfixe query/passage, contrairement à e5) → `semantic_text` l'applique correctement des deux côtés. Pour e5, les préfixes `query: ` / `passage: ` sont ajoutés par Elasticsearch, parce que le modèle intégré `.multilingual-e5-small` les déclare (`prefix_strings` de ses métadonnées) ; un e5 importé par Eland ou servi en externe ne les recevrait pas (voir `OUT_OF_SCOPE.md`). Simplicité opérationnelle, on garde les `retriever` haut-niveau ES. | OK pour cette infra ; le test `dense_vector` reste un sujet d'éval séparé. |
| D6 | Quantification d'index **`bbq_hnsw`** (défaut ES moderne) | Même stratégie que `semantic_text` applique par défaut depuis 8.19/9.1 ; bon rappel, mémoire d'index réduite. | `int8_hnsw` si l'on veut un compromis plus conservateur sur le rappel. |

---

## 4. Architecture cible

```
  Indexation / Requête sémantique
            │
            ▼
  ┌─────────────────────┐   Open Inference API (service "openai", url custom)
  │   Elasticsearch     │ ───────────────────────────────────────────┐
  │  semantic_text +    │                                             │
  │  inference endpoint │ ◄──── vecteurs 1024d ───────────────────┐   │
  └─────────────────────┘                                         │   ▼
                                                    ┌──────────────────────────────┐
                                                    │  llama-server --embedding      │
                                                    │  BGE-M3 GGUF, pooling cls      │
                                                    │  port 8090, CPU (dev)/GPU(test)│
                                                    └──────────────────────────────┘
```

Le service de **génération** (Gemma via llama.cpp, ou vLLM/ollama) reste inchangé et n'interfère pas avec ce service d'embedding.

---

## 5. Spécification — Service docker-compose `llamacpp-embed`

### 5.1 Service

À ajouter dans le `docker-compose.yml` de la stack `ollama`.

```yaml
  llamacpp-embed:
    image: ghcr.io/ggml-org/llama.cpp:server-cuda   # variante CPU si EMBED_NGL=0 et pas de GPU
    container_name: llamacpp-embed
    command: >
      -m /models/${EMBED_MODEL_FILE}
      --embedding
      --pooling ${EMBED_POOLING}
      --embd-normalize 2
      -ngl ${EMBED_NGL}
      --ctx-size ${EMBED_CTX_SIZE}
      --host 0.0.0.0
      --port ${EMBED_PORT}
      --alias ${EMBED_MODEL_ALIAS}
    volumes:
      - ${EMBED_MODELS_DIR}:/models
    ports:
      - "${EMBED_PORT}:${EMBED_PORT}"
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://localhost:${EMBED_PORT}/health"]
      interval: 15s
      timeout: 5s
      retries: 10
      start_period: 180s   # généreux : couvre le 1er téléchargement/chargement du modèle
    networks:
      - <réseau commun ES + stack>
    # GPU activé uniquement si EMBED_NGL > 0 ; voir D2 / question Q3
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
    # profiles: voir D1 / question Q1
```

> **Précision GPU** : la section `deploy.resources` ne doit être active qu'en environnement GPU. Prévoir soit deux fragments compose (override `docker-compose.gpu.yml`), soit un profil, plutôt qu'un `deploy` toujours présent qui échoue sur une machine sans GPU. À cadrer avec Q3.

### 5.2 Variables d'environnement (`llamacpp/.env`)

Suivre la convention existante (`LLAMACPP_MODEL_REPO`, etc.).

```dotenv
# --- Service embedding ---
EMBED_MODEL_REPO=bge-m3-GGUF                 # ou repo HF complet selon le script de download
EMBED_MODEL_FILE=bge-m3-Q8_0.gguf
EMBED_MODEL_ALIAS=bge-m3
EMBED_POOLING=cls                            # CLS pour BGE-M3 (NE PAS mettre mean)
EMBED_PORT=8090
EMBED_CTX_SIZE=2048                          # suffisant pour des chunks RAG ; limite VRAM/CPU
EMBED_MODELS_DIR=./models/embed
# Placement : 0 = CPU (dev 8 Go), 99 = tout GPU (test 16 Go)
EMBED_NGL=0
```

### 5.3 Téléchargement du modèle

Réutiliser le mécanisme de download du projet (curl). BGE-M3 Q8_0 est un **fichier unique** → non affecté par le bug de téléchargement des GGUF splittés.

```
https://huggingface.co/gpustack/bge-m3-GGUF/resolve/main/bge-m3-Q8_0.gguf
```

> Vérifier le repo GGUF retenu (plusieurs miroirs existent) et valider l'intégrité (`head -c 4` == `GGUF`, taille plausible).

### 5.4 Script de lancement

Créer `llamacpp/scripts/start-llamacpp-embed.sh` en miroir de `start-llamacpp.sh`, avec les flags embedding. Ne pas réutiliser le script de génération (le flag `--embedding` change le mode du serveur).

### 5.5 Critère de validation du service

```bash
curl -s http://localhost:8090/v1/embeddings \
  -H "Content-Type: application/json" \
  -d '{"input":"contrat à durée déterminée","model":"bge-m3"}' \
  | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data'][0]['embedding']))"
# attendu : 1024
```

---

## 6. Spécification — Configuration Elasticsearch

### 6.1 Pré-requis de version

| Fonctionnalité | Version ES minimale |
|---|---|
| Service d'inférence `openai` (url custom, externe) | 8.14 |
| `semantic_text` GA | 8.18 / 9.0 |
| `semantic_text` : chunking configurable + `index_options` (quantification) | **8.19 / 9.1** |

> **Cible recommandée : ≥ 8.19 (ou ≥ 9.1)** pour disposer du chunking et de la quantification configurables. À confirmer (Q9).

### 6.2 Inference endpoint (pont vers llama.cpp)

Créé **une fois**, référencé par son id. **Doit exister avant** tout index/template qui le référence (sinon échec de création d'index).

```json
PUT _inference/text_embedding/llamacpp-bge-m3
{
  "service": "openai",
  "service_settings": {
    "api_key": "ignored-by-llamacpp",
    "model_id": "bge-m3",
    "url": "http://llamacpp-embed:8090/v1/embeddings",
    "dimensions": 1024,
    "similarity": "cosine"
  }
}
```

Précisions :
- `url` utilise le **nom de service docker** (`llamacpp-embed`), pas `localhost`, si ES partage le réseau compose. Sinon `host.docker.internal` ou IP routable.
- `api_key` est **requis par le schéma `openai`** mais ignoré par llama.cpp ; mettre une valeur factice.
- Vérifier le schéma exact `service_settings` pour la version ES utilisée : selon la version, le service générique OpenAI-compatible peut s'appeler `openai` (avec `url`) ou exiger un service distinct. Tester sur la version cible (Q10).

### 6.3 Component template

Définit la structure réutilisable des index de recherche sémantique.

```json
PUT _component_template/rag-semantic-mappings
{
  "template": {
    "mappings": {
      "properties": {
        "content": {
          "type": "text",
          "copy_to": "content_semantic"
        },
        "content_semantic": {
          "type": "semantic_text",
          "inference_id": "llamacpp-bge-m3",
          "chunking_settings": {
            "strategy": "sentence",
            "max_chunk_size": 250,
            "sentence_overlap": 1
          },
          "index_options": {
            "dense_vector": {
              "type": "bbq_hnsw"
            }
          }
        }
      }
    }
  },
  "_meta": {
    "description": "Mappings RAG : BM25 sur content + semantic_text via endpoint externe llamacpp-bge-m3",
    "embedding_model": "bge-m3",
    "inference_id": "llamacpp-bge-m3"
  }
}
```

Précisions :
- `content` (type `text`) sert au **BM25 et à l'hybride**. `content_semantic` (type `semantic_text`) porte l'embedding. Le `copy_to` permet d'écrire une seule fois le texte source et d'alimenter les deux.
- `chunking_settings` : valeurs indicatives, à calibrer selon la taille réelle des documents (Q7).
- `index_options.dense_vector.type` : `bbq_hnsw` (D6). Les dimensions (1024) proviennent de l'inference endpoint, pas à redéclarer ici.
- BGE-M3 étant symétrique, le traitement identique requête/document de `semantic_text` est **correct** (aucun préfixe à gérer).

### 6.4 Index template

```json
PUT _index_template/rag-semantic
{
  "index_patterns": ["rag-*"],
  "composed_of": ["rag-semantic-mappings"],
  "priority": 200,
  "template": {
    "settings": {
      "number_of_shards": 1,
      "number_of_replicas": 0
    }
  },
  "_meta": {
    "description": "Index template recherche sémantique RAG (embedding externe llama.cpp)"
  }
}
```

> `number_of_replicas` à ajuster selon mono-nœud (dev) vs cluster (prod) — Q8.

### 6.5 Bootstrap idempotent

Script (ou init-container) exécuté après que ES **et** `llamacpp-embed` soient `healthy`, dans l'ordre :

1. Attendre `llamacpp-embed` healthy (et valider la sortie 1024d).
2. `PUT _inference/...` (idempotent : vérifier existence, créer si absent).
3. `PUT _component_template/...`
4. `PUT _index_template/...`

> Les `PUT` de templates sont idempotents (upsert). Pour l'inference endpoint, gérer le cas « déjà existant » sans échec.

---

## 7. Contraintes et points de vigilance

| Sujet | Contrainte |
|---|---|
| **VRAM dev 8 Go** | Embedding sur **CPU** (`EMBED_NGL=0`), GPU réservé à la génération. Ne pas tenter BGE-M3 GPU + Gemma 4B GPU simultanément. |
| **Pooling** | `cls` obligatoire pour BGE-M3. Une erreur ici dégrade le retrieval **sans message d'erreur**. |
| **Ordre de création ES** | inference endpoint → component template → index template → index. Inverser fait échouer la création d'index. |
| **Réseau** | ES et `llamacpp-embed` doivent partager un réseau docker ; l'URL de l'endpoint utilise le nom de service. |
| **Changement de modèle ultérieur** | Passer de BGE-M3 à un autre modèle = nouvel inference endpoint + **réindexation** (les vecteurs existants ne sont pas convertibles). Prévoir une convention de nommage versionnée (`llamacpp-bge-m3`, `llamacpp-<modele>`). |
| **Dimensions** | Mismatch `dimensions` endpoint ↔ sortie réelle du modèle = échec d'indexation. Valider 1024 en amont (§5.5). |
| **Healthcheck** | `start_period` généreux (≥ 180 s) pour absorber le 1er téléchargement/chargement (rappel : sous-dimensionner le start period a déjà posé problème côté vLLM dans ce projet). |
| **Agnosticité backend** | Le service embedding ne doit pas dépendre du profil de génération actif (D1). |

---

## 8. Questions ouvertes (à instruire par l'agent avant le plan)

- **Q1** — Placement du service embedding vis-à-vis des profils : toujours-up, présent dans les 3 profils, ou profil `embed` dédié ?
- **Q2** — Le réseau docker partagé entre ES et la stack `ollama` existe-t-il déjà, ou faut-il le créer/raccorder ?
- **Q3** — Comment la stack distingue-t-elle aujourd'hui dev (8 Go) et test (16 Go) ? (fichiers `.env` séparés, override compose, hôte ?) → conditionne le pilotage CPU/GPU du service.
- **Q4** — Mécanisme de download des modèles : curl scripté existant réutilisable tel quel pour `bge-m3-Q8_0.gguf` ? Emplacement du volume modèles d'embedding (partagé avec les modèles de génération ou séparé) ?
- **Q5** — Quantification GGUF : Q8_0 (proposé) ou fp16 ?
- **Q6** — Quantification d'index ES : `bbq_hnsw` (proposé) ou `int8_hnsw` ?
- **Q7** — Stratégie et taille de chunking : valeurs par défaut vs calibrées sur le corpus réel (taille typique des documents) ?
- **Q8** — Topologie ES : mono-nœud (dev) vs cluster (prod) → `number_of_replicas`, et y a-t-il un nœud ML encore utilisé en parallèle (migration depuis e5) ?
- **Q9** — Version exacte d'Elasticsearch déployée ? (détermine la disponibilité du chunking/quantification `semantic_text`.)
- **Q10** — Le service `openai` avec `url` custom est-il validé sur cette version ES, ou faut-il un autre service OpenAI-compatible ?
- **Q11** — Coexistence avec l'index e5 existant : on garde les deux en parallèle (comparaison) ou on migre ? Convention de nommage des index ?
- **Q12** — Bootstrap : script shell, init-container, ou intégration à un outil de provisioning déjà présent dans le projet ?

---

## 9. Critères d'acceptation

1. `docker compose --profile <actif> up` démarre `llamacpp-embed` healthy, quel que soit le profil de génération.
2. L'appel `/v1/embeddings` renvoie un vecteur de **1024** dimensions (§5.5).
3. Le bootstrap crée inference endpoint + component template + index template sans erreur, de façon idempotente (rejouable).
4. La création d'un index `rag-test` matche le template et accepte un document : le texte est indexé en BM25 (`content`) **et** embeddé via `semantic_text` (vérifier la présence des chunks/embeddings).
5. Une requête `semantic` sur `rag-test` retourne des résultats pertinents ; le service embedding est bien sollicité (logs `llamacpp-embed`).
6. En dev (8 Go), génération (Gemma) et embedding (BGE-M3 CPU) coexistent sans OOM GPU.
7. Aucune régression sur la stack de génération existante (profils inchangés).

---

## 10. Hors périmètre (rappel)

- Branchement dans l'interface de recherche et le pipeline de génération RAG.
- Définition des requêtes `retriever` (BM25+rerank, hybride, hybride+rerank) — couvertes fonctionnellement mais implémentées plus tard.
- Service de reranking (cross-encoder) : à spécifier séparément le moment venu.
- Évaluation comparative BGE-M3 vs e5 (hit-rate/MRR) : sujet d'éval distinct.
