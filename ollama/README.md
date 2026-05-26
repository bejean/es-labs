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

Copy the `ollama/` folder to the GPU host and run the same `up`. With more VRAM
you can switch to a bigger / better model in one env change:

```bash
OLLAMA_MODEL=qwen2.5:7b docker compose -f ollama/docker-compose.yml up -d
```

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

The default model `llama3.2:3b` (~2 GB) fits an 8 GB GPU (e.g. RTX 2070 Super).
That GPU also has room for an 8B (`llama3.1`, ~4.7 GB) or `qwen2.5:7b` (better FR).
**`LLM_MODEL` must equal `OLLAMA_MODEL`** on both sides.

```dotenv
# Same machine as search_api (needs extra_hosts: host-gateway on search_api):
LLM_BASE_URL=http://host.docker.internal:11434/v1
# Remote GPU host:
# LLM_BASE_URL=http://<gpu-host-ip>:11434/v1
LLM_API_KEY=ollama          # dummy value; Ollama ignores it
LLM_MODEL=llama3.2:3b        # == OLLAMA_MODEL
```

Then recreate the service: `docker compose up -d search_api`.

## Stop

```bash
make down
# or
docker compose -f ollama/docker-compose.yml down
```
