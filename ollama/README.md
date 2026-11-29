# Ollama stack — local or remote LLM for RAG

> **Planned (not started, 2026-11-30):** this stack will be reduced to llama.cpp
> (ollama and vLLM removed) and the folder renamed `llamacpp/` — see
> [`docs/plan-stack-ia-llamacpp.md`](../docs/plan-stack-ia-llamacpp.md).

Standalone, portable docker-compose stack running an **Ollama** server with an
**OpenAI-compatible** API on `/v1`. It simulates a *remote* LLM service consumed
by `search_api` (RAG, `/api/rag`) through `LLM_BASE_URL`:

- run it **on the dev machine** (basic GPU), or
- copy this `ollama/` folder to **another machine** (powerful GPU) and run it there.

It is fully decoupled from the main stack: no shared network, accessed only via
the published port `11434`.

## Prerequisites

A GPU is expected in both cases. Install the **NVIDIA Container Toolkit** and
verify Docker can reach the GPU:

```bash
# Debian / Ubuntu (see https://docs.ollama.com/ for the authoritative steps)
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
> Comment out the whole `deploy:` block in `docker-compose.yml` to run on CPU.

## Start — local (basic GPU)

The `make` targets below are part of this folder's own `Makefile`; run them
**from `ollama/`** (the folder is self-contained — no other repo file needed).

```bash
make ollama-up            # server + one-shot auto-pull of OLLAMA_MODELS + Open WebUI
# or, without the Makefile:
docker compose -f ollama/docker-compose.yml --profile ollama up -d
```

> The stack has three mutually exclusive generation profiles: `make ollama-up`
> (default engine), `make vllm-up` (OpenAI-compatible vLLM on `:8000/v1`), and
> `make llamacpp-up` (OpenAI-compatible llama.cpp on `:8080/v1`). **All three** are
> paired with the same shared **TEI** embedder (`tei-embed`, BGE-M3) for
> Elasticsearch — see [Embedding (TEI partagé)](#embedding-tei-partagé). See
> [vLLM — dépannage Error 803](#vllm--dépannage-error-803) for the vLLM runbook
> and [llama.cpp](#llamacpp) for the lightweight alternative.

The `ollama-pull` init service pulls the model into the server's named volume,
then exits 0. Check it:

```bash
docker compose -f ollama/docker-compose.yml ps        # ollama healthy, ollama-pull exited 0
docker compose -f ollama/docker-compose.yml exec ollama ollama list
curl http://localhost:11434/v1/models                 # OpenAI-compatible listing
```

## Start — remote machine (powerful GPU)

Copy the `ollama/` folder to the GPU host and run the same `up`. On a **16 GB
VRAM** GPU, `qwen2.5:14b` (~9 GB Q4) is the recommended RAG model: strong
instruction-following + `[n]` citations, very good French, comfortable context
margin. `mistral-nemo:12b` (~7 GB) is a French-native alternative.

Pull **several** models at once (space-separated `OLLAMA_MODELS`) so they all
appear in the RAG dropdown for empirical comparison:

```bash
OLLAMA_MODELS="qwen2.5:14b mistral-nemo:12b" \
OLLAMA_MAX_LOADED_MODELS=1 \
  docker compose -f ollama/docker-compose.yml up -d
```

> `OLLAMA_MAX_LOADED_MODELS=1` for 14B+ models: two of them do **not** co-reside
> in 16 GB, so pinning to one loaded model avoids OOM / eviction thrash.
>
> **Dev box 8 GB** (e.g. RTX 2070): `qwen2.5:14b` overflows → put `qwen2.5:7b`
> in `OLLAMA_MODELS` and set `LLM_MODEL` to it.

## Chat UI — Open WebUI (browser)

`make ollama-up` also starts **Open WebUI**, a browser chat front-end wired to this Ollama
server (`OLLAMA_BASE_URL=http://ollama:11434` on the stack's default network):

    open http://localhost:3000   # ${OPEN_WEBUI_PORT}, image tag :main (rolling latest)

First visit creates the admin account (local, stored in the `*-open-webui-data` volume).
Models pulled into Ollama (default `llama3.2:3b`) appear in the model picker.

## Pull another model ad-hoc

```bash
make pull-model MODEL=llama3.1
# or
docker compose -f ollama/docker-compose.yml exec ollama ollama pull llama3.1
```

## Wire it into `search_api` (main `.env`)

On a **16 GB GPU** the recommended RAG model is `qwen2.5:14b` (~9 GB Q4).
On a **dev box 8 GB** (e.g. RTX 2070), use `qwen2.5:7b` (~4.7 GB) instead — the
14B overflows. **`LLM_MODEL` must be one of the models in `OLLAMA_MODELS`.**

```dotenv
# Same machine as search_api (needs extra_hosts: host-gateway on search_api):
LLM_BASE_URL=http://host.docker.internal:11434/v1
# Remote GPU host:
# LLM_BASE_URL=http://<gpu-host-ip>:11434/v1
LLM_API_KEY=ollama          # dummy value; Ollama ignores it
LLM_MODEL=qwen2.5:14b        # one of OLLAMA_MODELS  (8 GB dev box → qwen2.5:7b)
```

Then recreate the service: `docker compose up -d search_api`.

To **compare several Ollama servers** in the RAG UI (e.g. this dev box vs. a
remote GPU host), declare them in the main `.env` via `OLLAMA_SERVERS` (root
URLs, no `/v1`) — each becomes a choice in the UI "serveur" menu, with its
models auto-discovered:

```dotenv
OLLAMA_SERVERS="laumou=http://laumou:11434,gpu16=http://<gpu-host>:11434"
```

## vLLM — dépannage Error 803

The `vllm` profile (`make vllm-up`) serves an **OpenAI-compatible** API on
`:8000/v1`. On some driver/GPU combos the engine fails to boot in a restart
loop with:

```text
RuntimeError: Unexpected error from cudaGetDeviceCount()
Error 803: system has unsupported display driver / cuda driver combination
```

**Cause** — a mismatch between the host NVIDIA driver and the `cuda-compat`
libraries bundled in the vLLM image: the container resolves `libcuda.so.1` from
the bundled `cuda-compat` stack instead of the host driver.

**Fix applied in this stack** — the `vllm` service runs through
`scripts/start-vllm.sh`. When `IA_STACK_VLLM_DISABLE_CUDA_COMPAT=1` (the default), the
wrapper removes `/etc/ld.so.conf.d/00-cuda-compat.conf` and refreshes the linker
cache (`ldconfig`) before `exec`-ing `vllm serve`, so the container resolves the
host driver's `libcuda`.

### Runbook

```bash
# 1) Verify the CUDA chain (5 steps; libcuda.so.1 must resolve in the vLLM image)
make vllm-cuda-check

# 2) (Re)start the vLLM profile
docker compose --profile vllm up -d --force-recreate vllm

# 3) Assert the running container uses the wrapper + fix
make vllm-assert-config

# 4) Check the API is up
curl -f http://localhost:8000/health        # → HTTP 200
```

If `make logs-vllm` still shows `Error 803`, keep `IA_STACK_VLLM_DISABLE_CUDA_COMPAT=1`,
pin `VLLM_IMAGE` to a newer vLLM tag, re-run the diagnostics, and as a last
resort update the host NVIDIA driver.

## llama.cpp

The `llamacpp` profile (`make llamacpp-up`) serves an **OpenAI-compatible** API
on `:8080/v1` via `llama-server` — a lightweight alternative to vLLM, with no API
key and a single served model. The model download is **decoupled** from serving:
the `llamacpp-pull` init service first downloads the GGUF (via `curl`, from the
public Hugging Face `resolve/main` URL) into the `*-llamacpp-models` volume, then
`llama-server -m <local file>` serves it. The GGUF is identified by two variables —
`LLAMACPP_MODEL_REPO` (default `Qwen/Qwen2.5-1.5B-Instruct-GGUF`) and
`LLAMACPP_MODEL_FILE` (default `qwen2.5-1.5b-instruct-q4_k_m.gguf`). The download is
idempotent (skipped if the file is already present) and runs automatically before
`llamacpp` via `depends_on: service_completed_successfully`. The id exposed in
`/v1/models` is `LLAMACPP_ALIAS`.

```bash
make llamacpp-up                              # start llama.cpp (GPU) + Open WebUI
curl -f http://localhost:8080/health          # → HTTP 200
curl http://localhost:8080/v1/models          # OpenAI-compatible listing (the alias)
```

The server handles `LLAMACPP_PARALLEL` concurrent requests (continuous batching,
on by default); each request gets `LLAMACPP_CTX_SIZE` tokens, the total allocated
context being `CTX_SIZE × PARALLEL` (proportional VRAM impact — lower `PARALLEL`,
down to `1`, to shrink the KV-cache back to the single-request footprint).

No `cuda-compat` fix (Error 803) is needed — that was specific to the vLLM image.

`llama-server` runs with `--jinja`, so it applies the GGUF's **embedded
chat_template** (correct `<start_of_turn>`/`[INST]`/… delimiters, single BOS,
server-side system-role folding) rather than its legacy heuristic. **Serve only
*instruct*/*chat* GGUFs**: a *base* model carries no chat_template, so the prompt
is malformed and the output incoherent (with `--jinja`, llama-server fails fast
instead of silently mis-templating). Same rule for vLLM and Ollama — pick
instruct/chat checkpoints. For vLLM specifically, a GGUF needs an explicit
`IA_STACK_VLLM_CHAT_TEMPLATE` file (`start-vllm.sh` errors out otherwise).

Both llama.cpp services run a **custom image** (`Dockerfile.llamacpp`) = the official
`ghcr.io/ggml-org/llama.cpp:${LLAMACPP_IMAGE_TAG}` plus the **Hugging Face CLI** (`hf`),
so models can be fetched/inspected from inside the container (`docker compose exec
llamacpp hf download …`, auth via `HF_TOKEN`). It builds automatically on the first
`make llamacpp-up`; force a rebuild after editing the Dockerfile with
`docker compose -f docker-compose.yml --profile llamacpp build`.

## Embedding (TEI partagé)

`tei-embed` is the **shared embedder** for Elasticsearch, **member of all three
generation profiles** (ollama/vllm/llamacpp): whichever generation profile is
active, the same embedder runs alongside it. It runs **HuggingFace Text
Embeddings Inference (TEI)** serving **`BAAI/bge-m3`** (1024 dims) on
`:8090/v1/embeddings`. TEI is purpose-built for embedding (dynamic batching,
Rust) → much higher batch throughput than `llama.cpp` for indexing.

| Service | Rôle | Port |
|---|---|---|
| `tei-embed` | **TEI** (BGE-M3) | `:8090/v1/embeddings` |
| `tei-rerank` | **TEI** cross-encoder (`BAAI/bge-reranker-v2-m3`, CPU or GPU, up to 100 texts per call) for the ES `rerank-fr` / `rerank-en` endpoints and `search_proxy` (OpenSearch rerank connector, Solr fallback) — see [`docs/specs-search-multi-backend.md`](../docs/specs-search-multi-backend.md) | `:8091/rerank` |

**Switch search (CPU) / index (GPU).** The GPU is taken by generation, so in
**search mode** (`*-up`) `tei-embed` runs the **CPU image** (`cpu-1.9`, GPU-less
safe). In **index mode** (`*-up-index`) the generation service + its Open WebUI
are **stopped** to free the GPU, and `tei-embed` is recreated on the **GPU**
(Turing `turing-1.9`) by layering `docker-compose.embed-gpu.yml`; the target then
waits on `:8090/health`. Index mode is temporary — return to search with `*-up`.

> The Turing image is **experimental** (flash-attn off for precision); `make`
> pulls it on first `*-up-index`. The CPU image needs no GPU at all. Both images
> serve `:80` (mapped `:8090`), same model/pooling/port — the volume `tei-models`
> is shared, so switching CPU↔GPU does **not** re-download the safetensors.

```bash
make llamacpp-up                              # search mode : llama.cpp (GPU) + Open WebUI + tei-embed (CPU)
make embed-logs                               # tail tei-embed → expect "Pooling: Cls" + "BAAI/bge-m3"
make embed-check                              # assert /v1/embeddings → dims = 1024
curl -f http://localhost:8090/health          # → HTTP 200

make llamacpp-up-index                        # index mode : génération arrêtée, tei-embed recréé sur GPU (attend :8090)
make llamacpp-up                              # retour search : tei-embed repasse en CPU, génération relancée
```

The same `*-up` / `*-up-index` pair exists for the other profiles
(`ollama-up` / `ollama-up-index`, `vllm-up` / `vllm-up-index`).

**llama.cpp all-GPU mode (`LLAMACPP_TEI_GPU=1`).** llama.cpp is the preferred
engine (Ollama is historical, vLLM for one-off tests; the three never run
together). On a card that holds llama.cpp **and** both TEI services — 16 GB,
e.g. `laumou` (RTX 5060 Ti, `TEI_IMAGE_GPU=…:120-1.9` Blackwell image) — set
`LLAMACPP_TEI_GPU=1` in that machine's `ollama/.env`: `make llamacpp-up` then
layers `docker-compose.embed-gpu.yml` and starts llama.cpp, Open WebUI,
`tei-embed` **and** `tei-rerank`, both TEI on the GPU. No index/search switch:
indexing, search, rerank and RAG all run at once. Keep `TEI_MAX_BATCH_TOKENS`
≤ 65536 there, since TEI shares the card with llama.cpp. The local 8 GB card
keeps `LLAMACPP_TEI_GPU=0` (default) and the `llamacpp-up` / `llamacpp-up-index`
pair.

| `make …` (llama.cpp) | llama.cpp | Open WebUI | `tei-embed` | `tei-rerank` |
|---|---|---|---|---|
| `llamacpp-up`, `LLAMACPP_TEI_GPU=0` | started (GPU) | started | CPU | CPU |
| `llamacpp-up`, `LLAMACPP_TEI_GPU=1` | started (GPU) | started | **GPU** | **GPU** |
| `llamacpp-up-index` | **stopped** | **stopped** | GPU (recreated) | unchanged |
| `down` | stopped | stopped | stopped | stopped |

The ES inference endpoint (`elasticsearch/inference-endpoints/bge-m3.json`,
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
docker compose -f ollama/docker-compose.yml --profile ollama --profile vllm --profile llamacpp down
```

## Téléchargement de modèles 
```bash
make llamacpp-exec

root@45ec98057cfc:/app#curl -L -C - \
  https://huggingface.co/unsloth/gemma-3-4b-it-GGUF/resolve/main/gemma-3-4b-it-Q4_K_M.gguf \
  -o /cache/gemma-3-4b-it-Q4_K_M.gguf
```