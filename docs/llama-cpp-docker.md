# llama.cpp sous Docker / docker-compose

Synthèse pratique pour faire tourner un serveur d'inférence LLM `llama-server` en conteneur, en CPU ou GPU, dans une stack `docker-compose`.

## Images officielles (`ghcr.io/ggml-org/llama.cpp`)

Trois variantes de base, multi-arch (`amd64`, `arm64`, `s390x`) :

| Tag | Contenu | Usage |
|-----|---------|-------|
| `:server` | uniquement `llama-server` (HTTP, API compatible OpenAI) | **stack compose** |
| `:light` | `llama-cli` + `llama-completion` | CLI |
| `:full` | les deux + outils de conversion/quantification GGUF | conversion modèles |

Déclinaisons GPU/accélérateur via suffixe : `-cuda` (CUDA 12), `-cuda13`, `-rocm`, `-vulkan`, `-intel` (SYCL), `-musa`, `-openvino`.

> Les images GPU ne sont pas testées par la CI au-delà du build. Pour une config CUDA/ROCm spécifique, un build local est nécessaire.

Le point d'entrée par défaut de `:server` est `llama-server`, donc `command:` ne contient que les flags.

---

## docker-compose.yml — CPU

```yaml
services:
  llama:
    image: ghcr.io/ggml-org/llama.cpp:server
    container_name: llama-server
    ports:
      - "8080:8080"
    volumes:
      # GGUF pré-téléchargés sur l'hôte, montés en lecture seule
      - ./models:/models:ro
    command: >
      --model /models/mistral-7b-instruct-v0.2.Q4_K_M.gguf
      --host 0.0.0.0          # OBLIGATOIRE pour exposer hors du conteneur
      --port 8080
      --ctx-size 4096         # fenêtre de contexte (coût mémoire linéaire)
      --threads 8             # = nombre de cœurs PHYSIQUES, pas au-delà
      --parallel 4            # slots de requêtes concurrentes
      --cont-batching         # batching continu inter-requêtes (débit)
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/health"]
      interval: 30s
      timeout: 5s
      retries: 3
    deploy:
      resources:
        limits:
          memory: 8g          # garde-fou OOM, à dimensionner selon le modèle
```

Démarrage : `docker compose up -d`. Le serveur est sur `http://localhost:8080`.

---

## docker-compose.yml — GPU NVIDIA

Prérequis hôte : pilote NVIDIA + [nvidia-container-toolkit](https://github.com/NVIDIA/nvidia-container-toolkit).

```yaml
services:
  llama:
    image: ghcr.io/ggml-org/llama.cpp:server-cuda
    container_name: llama-server
    ports:
      - "8080:8080"
    volumes:
      - ./models:/models:ro
    command: >
      --model /models/mistral-7b-instruct-v0.2.Q4_K_M.gguf
      --host 0.0.0.0
      --port 8080
      --ctx-size 4096
      --n-gpu-layers 99       # offload max ; réduire si VRAM insuffisante
      --threads 4             # moins critique en GPU (couches non offloadées)
      --parallel 4
      --cont-batching
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/health"]
      interval: 30s
      timeout: 5s
      retries: 3
    # Équivalent compose de `docker run --gpus all`
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all       # ou un entier pour n GPU
              capabilities: [gpu]
```

`--n-gpu-layers 99` offload le maximum de couches. L'offload partiel est toléré : les couches qui ne tiennent pas en VRAM tournent sur CPU.

---

## Variante : auto-download depuis HuggingFace

`llama-server` lit directement les variables `LLAMA_ARG_*`, ce qui évite de passer par `command:` et sépare proprement config et image.

```yaml
services:
  llama:
    image: ghcr.io/ggml-org/llama.cpp:server
    container_name: llama-server
    ports:
      - "8080:8080"
    environment:
      # format <repo-huggingface>:<quant>
      LLAMA_ARG_HF_REPO: "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF:q5_k_m"
      LLAMA_ARG_CTX_SIZE: "4096"
      LLAMA_ARG_N_GPU_LAYERS: "0"   # 99 si image -cuda
    restart: unless-stopped
```

Le modèle est téléchargé au premier démarrage (prévoir un volume pour le cache si l'on ne veut pas re-télécharger à chaque recréation du conteneur).

---

## Téléchargement manuel des GGUF (approche volume)

```bash
mkdir -p ./models
wget -O ./models/mistral-7b-instruct-v0.2.Q4_K_M.gguf \
  https://huggingface.co/TheBloke/Mistral-7B-Instruct-v0.2-GGUF/resolve/main/mistral-7b-instruct-v0.2.Q4_K_M.gguf
```

---

## Flags `llama-server` utiles

| Flag | Rôle |
|------|------|
| `--threads` | nombre de cœurs physiques ; au-delà → contention |
| `--ctx-size` | fenêtre de contexte, coût mémoire linéaire |
| `--n-gpu-layers` | couches offloadées sur GPU |
| `--parallel N` | N slots de requêtes concurrentes |
| `--cont-batching` | batching continu inter-requêtes (débit) |
| `--batch-size` | taille batch logique (défaut 2048), utile pour prompts longs |
| `--mlock` | empêche le swap des poids sur disque |
| `--mmproj` | projecteur multimodal (modèles vision) |

---

## API (compatible OpenAI)

Endpoints :

- `GET /health` → `{"status":"ok"}` (utilisé par le healthcheck)
- `POST /completion` → prompt simple
- `POST /v1/chat/completions` → format OpenAI Chat

Test rapide :

```bash
curl http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [{"role": "user", "content": "What is container orchestration?"}],
    "temperature": 0.7,
    "max_tokens": 256
  }'
```

Client Python :

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:8080/v1",
    api_key="not-needed"  # llama.cpp n'exige pas de clé
)

response = client.chat.completions.create(
    model="local-model",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Explain microservices architecture."}
    ],
    max_tokens=512,
    temperature=0.7,
)
print(response.choices[0].message.content)
```

---

## Quantification (modèles 7B)

| Quant | Taille | Qualité | Vitesse |
|-------|--------|---------|---------|
| Q2_K | ~2.7 GB | basse | la plus rapide |
| Q4_K_M | ~4.1 GB | bon | rapide |
| Q5_K_M | ~4.8 GB | meilleur | modéré |
| Q6_K | ~5.5 GB | très bon | lent |
| Q8_0 | ~7.2 GB | ≈ FP16 | le plus lent |

**Q4_K_M** = compromis par défaut recommandé. Q5_K_M / Q6_K si la qualité prime et que la RAM le permet.

---

## Cas ARM / Raspberry Pi

L'image officielle `:server` existe en `arm64` et évite un build de 20-30 min, mais ne donne pas accès au GPU intégré du Pi. Pour exploiter ce GPU, build local depuis Debian avec `cmake -B build -DLLAMA_CURL=OFF` (désactive le download intégré → modèles injectés via volume), puis accès aux devices :

```yaml
services:
  llama:
    image: llama-demo
    build:
      context: .
    devices:
      - "/dev/dri/card1:/dev/dri/card1"
      - "/dev/dri/renderD128:/dev/dri/renderD128"
    ports:
      - "8000:8000"
    volumes:
      - ./models:/models:ro
    command: >
      --no-mmap --no-warmup
      --model /models/Qwen3-VL-2B-Instruct-Q8_0.gguf
      --mmproj /models/mmproj-F32.gguf
      --port 8000 --host 0.0.0.0
      --predict 512 --temp 0.7 --top-p 0.8 --top-k 20 --presence-penalty 1.5
    restart: unless-stopped
```

Perf observée : ~4.8 tokens/s sur Pi 5 16 GB avec Qwen3-VL-2B Q8. La faible RAM limite vite la taille du contexte.

---

## Build custom (figer une version / flags CPU)

```dockerfile
FROM ubuntu:22.04 AS builder
RUN apt-get update && apt-get install -y build-essential cmake git \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/ggml-org/llama.cpp.git /build
WORKDIR /build
RUN cmake -B build -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON \
    && cmake --build build --target llama-server -j$(nproc)

FROM ubuntu:22.04
RUN apt-get update && apt-get install -y libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /build/build/bin/llama-server /usr/local/bin/llama-server
EXPOSE 8080
ENTRYPOINT ["llama-server"]
```

Référencer ensuite ce build dans compose via la clé `build:` au lieu de `image:`.

---

## Sources

- Documentation officielle Docker — github.com/ggml-org/llama.cpp/blob/master/docs/docker.md
- fboulnois/llama-cpp-docker (variables `LLAMA_ARG_*`, modèles HF)
- oneuptime.com — guide CPU/GPU, quantification, tuning
- hashbangcode.com — cas Raspberry Pi / ARM
- blog.stephane-robert.info — serveur d'inférence llama.cpp
