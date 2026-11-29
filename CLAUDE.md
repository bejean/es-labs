# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an Elasticsearch/NLP laboratory organised by thematic family
under `themes/`:
1. **`enrichment`** — Named Entity Recognition + Keywords extraction
   (multiple backends, batch + REST API + Flask UI).
2. **`semantic_search`** — bilingual EN/FR blog search prototype with
   4 retrieval modes (`bm25`, `bm25_rerank`, `semantic`, `hybrid`).
3. **`search_proxy`** (lots 2-4: ES, OpenSearch and Solr adapters, CLI
   `python -m themes.search_proxy`, UI page `/compare` with RAG per result
   list via `/api/proxy/*`) — multi-engine
   (Elasticsearch / OpenSearch / Solr 10.1) vector search & RAG test
   tool, native features of each engine; see
   [`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md).

For project layout, commands, ports and Quick Starts, see
[`README.md`](README.md).

## Key Architecture Components

See [`README.md`](README.md) (Components + Project structure) for the
authoritative breakdown of modules, blueprints, scripts and shared
infrastructure across both families.

## Accès aux services des stacks docker

- Pour acceder à un service, tu dois passer par le host docker host.docker.internal