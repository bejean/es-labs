# Ollama stack — local or remote LLM for RAG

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
make up                   # server + one-shot auto-pull of OLLAMA_MODEL (llama3.2:3b)
# or, without the Makefile:
docker compose -f ollama/docker-compose.yml up -d
```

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
OLLAMA_MODEL=qwen2.5:14b \
OLLAMA_MODELS="qwen2.5:14b mistral-nemo:12b" \
OLLAMA_MAX_LOADED_MODELS=1 \
  docker compose -f ollama/docker-compose.yml up -d
```

> `OLLAMA_MAX_LOADED_MODELS=1` for 14B+ models: two of them do **not** co-reside
> in 16 GB, so pinning to one loaded model avoids OOM / eviction thrash.
>
> **Dev box 8 GB** (e.g. RTX 2070): `qwen2.5:14b` overflows → use `qwen2.5:7b`
> on both sides (`OLLAMA_MODEL` and `LLM_MODEL`).

## Chat UI — Open WebUI (browser)

`make up` also starts **Open WebUI**, a browser chat front-end wired to this Ollama
server (`OLLAMA_BASE_URL=http://ollama:11434` on the stack's default network):

    open http://localhost:3000   # ${OPEN_WEBUI_PORT}, image tag :main (rolling latest)

First visit creates the admin account (local, stored in the `*-open-webui-data` volume).
Models pulled into Ollama (default `llama3.2:3b`) appear in the model picker.

## Pull another model ad-hoc

```bash
make pull MODEL=llama3.1
# or
docker compose -f ollama/docker-compose.yml exec ollama ollama pull llama3.1
```

## Wire it into `search_api` (main `.env`)

On a **16 GB GPU** the recommended RAG model is `qwen2.5:14b` (~9 GB Q4).
On a **dev box 8 GB** (e.g. RTX 2070), use `qwen2.5:7b` (~4.7 GB) instead — the
14B overflows. **`LLM_MODEL` must equal `OLLAMA_MODEL`** on both sides.

```dotenv
# Same machine as search_api (needs extra_hosts: host-gateway on search_api):
LLM_BASE_URL=http://host.docker.internal:11434/v1
# Remote GPU host:
# LLM_BASE_URL=http://<gpu-host-ip>:11434/v1
LLM_API_KEY=ollama          # dummy value; Ollama ignores it
LLM_MODEL=qwen2.5:14b        # == OLLAMA_MODEL  (8 GB dev box → qwen2.5:7b)
```

Then recreate the service: `docker compose up -d search_api`.

To **compare several Ollama servers** in the RAG UI (e.g. this dev box vs. a
remote GPU host), declare them in the main `.env` via `OLLAMA_SERVERS` (root
URLs, no `/v1`) — each becomes a choice in the UI "serveur" menu, with its
models auto-discovered:

```dotenv
OLLAMA_SERVERS="laumou=http://laumou:11434,gpu16=http://<gpu-host>:11434"
```

## Stop

```bash
make down
# or
docker compose -f ollama/docker-compose.yml down
```
