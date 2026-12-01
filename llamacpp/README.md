# llama.cpp stack — local or remote LLM for RAG

Standalone, portable docker-compose stack running a **llama.cpp** server
(`llama-server`) with an **OpenAI-compatible** API on `/v1`, plus the TEI
embedding / rerank servers. It simulates a *remote* LLM service consumed by
`search_api` (RAG, `/api/rag`) through `LLM_BASE_URL` / `LLAMACPP_SERVERS`:

- run it **on the dev machine** (basic GPU), or
- copy this `llamacpp/` folder to **another machine** (powerful GPU) and run it there.

It is fully decoupled from the main stack: no shared network, accessed only via
the published ports (`8080` LLM, `8090` embeddings, `8091` rerank, `3000` Open WebUI).

## Prerequisites

A GPU is expected in both cases. Install the **NVIDIA Container Toolkit** and
verify Docker can reach the GPU:

```bash
# Debian / Ubuntu
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
  | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker

# Verify
docker run --rm --gpus all ubuntu nvidia-smi
```

> **CPU fallback** — no GPU or toolkit? The `up` fails on the `nvidia` driver.
> Comment out the `deploy:` block of the `llamacpp` service in
> `docker-compose.yml` to run on CPU.

## Start

The `make` targets below are part of this folder's own `Makefile`; run them
**from `llamacpp/`** (or `make -C llamacpp …` from the repo root; the folder is
self-contained — no other repo file needed). `make help` lists them.

| Target | Effect |
|---|---|
| `llamacpp-up` | llama.cpp (GPU) + Open WebUI + `tei-embed` / `tei-rerank` (CPU, or GPU if `LLAMACPP_TEI_GPU=1`) |
| `llamacpp-up-index` | index mode: llama.cpp + Open WebUI stopped, `tei-embed` recreated on the GPU |
| `llamacpp-pull` | download the GGUF model only (init service) |
| `llamacpp-models` | list the GGUF files in the `/cache` volume |
| `llamacpp_image_build` | build the custom llama.cpp image (+ `hf` CLI) |
| `llamacpp-exec`, `llamacpp-restart`, `llamacpp-logs`, `llamacpp-logs-webui` | shell, restart, logs |
| `embed-check`, `embed-logs` | assert `/v1/embeddings` returns 1024 dims, tail `tei-embed` logs |
| `gpu-info` | detected GPU, selected GPU profile and effective GPU settings (see [GPU profiles](#gpu-profiles)) |
| `status`, `logs`, `gpu` | `ps`, all logs, `nvidia-smi` |
| `down`, `reset` | stop the stack (`reset` also deletes the volumes) |
| `push-to-remote`, `diff-remote` | rsync this folder to `REMOTE_USER@REMOTE_HOST:REMOTE_DEST` (default `dom@laumou:~/llamacpp`, `.env` included), or dry-run it |

```bash
make llamacpp-up                              # start llama.cpp (GPU) + Open WebUI + TEI
curl -f http://localhost:8080/health          # → HTTP 200
curl http://localhost:8080/v1/models          # OpenAI-compatible listing (the alias)
```

## llama.cpp

The `llamacpp` profile serves an **OpenAI-compatible** API on `:8080/v1` via
`llama-server`, with no API key and a single served model. The model download is
**decoupled** from serving: the `llamacpp-pull` init service first downloads the
GGUF (via `curl`, from the public Hugging Face `resolve/main` URL) into the
`*-llamacpp-models` volume, then `llama-server -m <local file>` serves it. The GGUF
is identified by two variables — `LLAMACPP_MODEL_REPO` (default
`Qwen/Qwen2.5-1.5B-Instruct-GGUF`) and `LLAMACPP_MODEL_FILE` (default
`qwen2.5-1.5b-instruct-q4_k_m.gguf`). The download is idempotent (skipped if the
file is already present) and runs automatically before `llamacpp` via
`depends_on: service_completed_successfully`. The id exposed in `/v1/models` is
`LLAMACPP_ALIAS`.

The server handles `LLAMACPP_PARALLEL` concurrent requests (continuous batching,
on by default); each request gets `LLAMACPP_CTX_SIZE` tokens, the total allocated
context being `CTX_SIZE × PARALLEL` (proportional VRAM impact — lower `PARALLEL`,
down to `1`, to shrink the KV-cache back to the single-request footprint).

`llama-server` runs with `--jinja`, so it applies the GGUF's **embedded
chat_template** (correct `<start_of_turn>`/`[INST]`/… delimiters, single BOS,
server-side system-role folding) rather than its legacy heuristic. **Serve only
*instruct*/*chat* GGUFs**: a *base* model carries no chat_template, so the prompt
is malformed and the output incoherent (with `--jinja`, llama-server fails fast
instead of silently mis-templating). `scripts/probe-chat-template.sh <model>`
sends a sentinel prompt to check the rendered template in the server logs.

Both llama.cpp services run a **custom image** (`Dockerfile.llamacpp`) = the official
`ghcr.io/ggml-org/llama.cpp:${LLAMACPP_IMAGE_TAG}` plus the **Hugging Face CLI** (`hf`),
so models can be fetched/inspected from inside the container (`docker compose exec
llamacpp hf download …`, auth via `HF_TOKEN`). It builds automatically on the first
`make llamacpp-up`; force a rebuild after editing the Dockerfile with
`make llamacpp_image_build`.

## Chat UI — Open WebUI (browser)

`make llamacpp-up` also starts **Open WebUI**, a browser chat front-end wired to
the llama.cpp server (`OPENAI_API_BASE_URL=http://llamacpp:8080/v1` on the
stack's default network):

    open http://localhost:3000   # ${OPEN_WEBUI_PORT}, image tag :main (rolling latest)

First visit creates the admin account (local, stored in the
`*-open-webui-llamacpp-data` volume).

## Wire it into `search_api` (main `.env`)

```dotenv
# Env default; infer-host = this machine or the remote GPU host (make infer-local / infer-remote):
LLM_BASE_URL=http://infer-host:8080/v1
LLM_API_KEY=not-needed       # dummy value; llama.cpp ignores it
LLM_MODEL=gemma-3-4b-it-Q4_K_M   # the served alias (LLAMACPP_ALIAS)
# Optional — several llama.cpp servers in the RAG UI "Serveur LLM" menu
# (root URLs, no /v1; the served model is auto-discovered via /v1/models).
# Unset → a single "Défaut (env)" server derived from LLM_BASE_URL.
LLAMACPP_SERVERS="llamacpp=http://infer-host:8080"
```

Then recreate the service: `docker compose up -d search_api`.

## Remote machine (powerful GPU)

`make push-to-remote` copies this folder to the GPU host (`REMOTE_HOST`,
`REMOTE_USER`, `REMOTE_DEST`), **`.env` included**: the `.env` holds no
GPU-dependent value (those come from the [GPU profile](#gpu-profiles) selected
on each host), so the same `.env` fits every host. `make diff-remote` shows
beforehand which remote files would be overwritten. Then run `make gpu-info`
and `make llamacpp-up` there.

## Embedding (TEI)

`tei-embed` is the embedder for Elasticsearch, started with llama.cpp. It runs
**HuggingFace Text Embeddings Inference (TEI)** serving **`BAAI/bge-m3`**
(1024 dims) on `:8090/v1/embeddings`. TEI is purpose-built for embedding
(dynamic batching, Rust) → much higher batch throughput than `llama.cpp` for
indexing.

| Service | Rôle | Port |
|---|---|---|
| `tei-embed` | **TEI** (BGE-M3) | `:8090/v1/embeddings` |
| `tei-rerank` | **TEI** cross-encoder (`BAAI/bge-reranker-v2-m3`, CPU or GPU, up to 100 texts per call) for the Elasticsearch `rerank-fr` / `rerank-en` endpoints and `search_proxy` (OpenSearch rerank connector, Solr fallback) — see [`docs/specs-search-multi-backend.md`](../docs/specs-search-multi-backend.md) | `:8091/rerank` |

**Switch search (CPU) / index (GPU).** The GPU is taken by generation, so in
**search mode** (`llamacpp-up`) `tei-embed` runs the **CPU image** (`cpu-1.9`,
GPU-less safe). In **index mode** (`llamacpp-up-index`) llama.cpp + Open WebUI
are **stopped** to free the GPU, and `tei-embed` is recreated on the **GPU**
(Turing `turing-1.9`) by layering `docker-compose.embed-gpu.yml`; the target then
waits on `:8090/health`. Index mode is temporary — return to search with
`llamacpp-up`.

> The Turing image is **experimental** (flash-attn off for precision); `make`
> pulls it on first `llamacpp-up-index`. The CPU image needs no GPU at all. Both
> images serve `:80` (mapped `:8090`), same model/pooling/port — the volume
> `tei-models` is shared, so switching CPU↔GPU does **not** re-download the
> safetensors.

```bash
make llamacpp-up                              # search mode : llama.cpp (GPU) + Open WebUI + tei-embed (CPU)
make embed-logs                               # tail tei-embed → expect "Pooling: Cls" + "BAAI/bge-m3"
make embed-check                              # assert /v1/embeddings → dims = 1024
curl -f http://localhost:8090/health          # → HTTP 200

make llamacpp-up-index                        # index mode : génération arrêtée, tei-embed recréé sur GPU (attend :8090)
make llamacpp-up                              # retour search : tei-embed repasse en CPU, génération relancée
```

**All-GPU mode (`LLAMACPP_TEI_GPU=1`).** On a card that holds llama.cpp **and**
both TEI services — 16 GB, e.g. `laumou` (RTX 5060 Ti, `TEI_IMAGE_GPU=…:120-1.9`
Blackwell image) — `make llamacpp-up` layers `docker-compose.embed-gpu.yml` and
starts llama.cpp, Open WebUI, `tei-embed` **and** `tei-rerank`, both TEI on the
GPU. No index/search switch: indexing, search, rerank and RAG all run at once.
`TEI_MAX_BATCH_TOKENS` stays ≤ 65536 there, since TEI shares the card with
llama.cpp. The local 8 GB card keeps `LLAMACPP_TEI_GPU=0` and the
`llamacpp-up` / `llamacpp-up-index` pair. These values come from the GPU profile
(below), not from `.env`.

### GPU profiles

The GPU-dependent settings — `TEI_IMAGE_GPU` (the TEI image must match the
card's compute capability), `TEI_MAX_BATCH_TOKENS` and `LLAMACPP_TEI_GPU` — live
in `gpu-profiles/<profile>.env`, one file per kind of card, versioned and sent by
`push-to-remote`. The Makefile reads the first GPU from `nvidia-smi` and picks
`cc<compute capability>-<VRAM in GB>g`:

| Profile | Card | `TEI_IMAGE_GPU` | `LLAMACPP_TEI_GPU` |
|---|---|---|---|
| `cc7.5-8g` | Turing 8 GB (RTX 2070, dev box) | `turing-1.9` | `0` |
| `cc12.0-16g` | Blackwell 16 GB (RTX 5060 Ti, laumou) | `120-1.9` | `1` |

- `make gpu-info` shows the detected GPU, the profile and the effective values.
- `llamacpp-up` / `llamacpp-up-index` stop with an error when no profile matches
  (or no GPU is seen): create `gpu-profiles/<name>.env` for the new card (TEI
  image tags per architecture: `turing-1.9`, `86-1.9`, `89-1.9`, `hopper-1.9`,
  `120-1.9`…), or force one with `GPU_PROFILE=<name>` on the command line
  (in `.env` it would follow `push-to-remote` to every host).
- Precedence: command line > `llamacpp/.env` > profile. The profile is passed to
  docker compose as a first `--env-file`, `.env` as the second, which wins. Keep
  these three variables out of `.env`: it is shared by all hosts.

| `make …` | llama.cpp | Open WebUI | `tei-embed` | `tei-rerank` |
|---|---|---|---|---|
| `llamacpp-up`, `LLAMACPP_TEI_GPU=0` | started (GPU) | started | CPU | CPU |
| `llamacpp-up`, `LLAMACPP_TEI_GPU=1` | started (GPU) | started | **GPU** | **GPU** |
| `llamacpp-up-index` | **stopped** | **stopped** | GPU (recreated) | unchanged |
| `down` | stopped | stopped | stopped | stopped |

The Elasticsearch inference endpoint (`elasticsearch/inference-endpoints/bge-m3.json`,
`host.docker.internal:8090/v1/embeddings`, 1024 dims) is **unchanged** — the URL
is host:port based, not service-name based.

> **Réindexation** — TEI serves `bge-m3` in fp16/fp32, whereas the historical
> embedder served the Q8 GGUF. Same model/pooling (CLS)/L2-norm, but different
> quantization → slightly different vectors. Les index `crawl-semantic-m3-*`
> bâtis avec l'ancien embedder GGUF Q8 doivent être **réindexés** sous TEI (hors
> périmètre de cette stack).

## Stop

```bash
make down
# or
docker compose -f llamacpp/docker-compose.yml --profile llamacpp down
```

## Téléchargement de modèles 
```bash
make llamacpp-exec

root@45ec98057cfc:/app#curl -L -C - \
  https://huggingface.co/unsloth/gemma-3-4b-it-GGUF/resolve/main/gemma-3-4b-it-Q4_K_M.gguf \
  -o /cache/gemma-3-4b-it-Q4_K_M.gguf
```
