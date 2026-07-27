# ---- Stage 1: base ----
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/cache/hf \
    TRANSFORMERS_CACHE=/cache/hf \
    FLAIR_CACHE_ROOT=/cache/flair \
    SPACY_DATA=/cache/spacy

RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        g++ \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN mkdir -p /cache/hf /cache/flair /cache/spacy

WORKDIR /app

# ---- Stage 2: deps (installs heavy NLP requirements once) ----
FROM base AS deps

COPY themes/enrichment/rest_api/requirements.txt /tmp/req-api.txt
COPY themes/semantic_search/rest_api/requirements.txt /tmp/req-search.txt
COPY requirements-batch.txt /tmp/req-scripts.txt

RUN pip install --upgrade pip setuptools wheel \
    && pip install -r /tmp/req-api.txt \
    && pip install -r /tmp/req-search.txt \
    && pip install -r /tmp/req-scripts.txt \
    && pip install gunicorn

# ---- Stage 3: dev (code mounted as volume at runtime) ----
FROM deps AS dev

ENV PYTHONPATH=/app
EXPOSE 5000 8000

CMD ["python", "-c", "print('dev image — override command via docker compose')"]

# ---- Stage 4: prod (code baked into the image) ----
FROM deps AS prod

COPY themes/ /app/themes/
COPY shared/ /app/shared/
COPY config.py requirements-batch.txt /app/
COPY crawler/ /app/crawler/

ENV PYTHONPATH=/app
EXPOSE 5000 8000

CMD ["python", "themes/enrichment/start_rest_api.py"]
