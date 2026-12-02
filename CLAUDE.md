# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an Elasticsearch/NLP laboratory organised by thematic family
under `themes/`:
1. **`enrichment`** — Named Entity Recognition + Keywords extraction
   (multiple backends, batch + REST API + Flask UI).
2. **`semantic_search`** — bilingual EN/FR blog search prototype with
   4 retrieval modes (`bm25`, `bm25_rerank`, `semantic`, `hybrid`).
3. **`search_proxy`** (lots 2-4 and 7: Elasticsearch, OpenSearch and Solr adapters, CLI
   `python -m themes.search_proxy`, UI page `/` (formerly `/compare`, Elasticsearch-only page now `/elasticsearch`) with RAG per result
   list, preselection, rerank window and debug via `/api/proxy/*`) — multi-engine
   (Elasticsearch / OpenSearch / Solr 10.1) vector search & RAG test
   tool, native features of each engine; see
   [`docs/specs-search-multi-backend.md`](docs/specs-search-multi-backend.md).

For project layout, commands, ports and Quick Starts, see
[`README.md`](README.md).

## Key Architecture Components

See [`README.md`](README.md) (Components + Project structure) for the
authoritative breakdown of modules, blueprints, scripts and shared
infrastructure across both families.

## Journal de l'étude comparative

Le but des lots `search_proxy` est de produire une étude comparative
Elasticsearch / OpenSearch / Solr et des articles de blog. Pendant toute
implémentation, consigner dans le même lot de modifications que le code :
- les problèmes rencontrés et comment ils ont été résolus ;
- les différences de comportement entre les trois moteurs ;
- les contournements et la façon dont ils sont implémentés (fichiers,
  cibles make, réglages). Exemples : nœuds ML d'Elasticsearch sur CPU seulement,
  d'où l'appel à un service d'inférence externe (TEI) ; limites de Solr qui
  imposent la variante `solr-chunks` ; sensibilité de la recherche
  sémantique au cycle de vie des segments Lucene (Elasticsearch, Solr), à la
  différence de faiss (OpenSearch).

Chaque information n'est écrite qu'à un seul endroit, sans doublon :
- **écart entre moteurs** (constat, cause, contournement, implémentation,
  impossibilités) : uniquement dans
  [`docs/etude-comparative-ecarts-moteurs.md`](docs/etude-comparative-ecarts-moteurs.md),
  plus une ligne datée (titre + lien §n) dans la chronologie de
  [`docs/etude-comparative-journal.md`](docs/etude-comparative-journal.md) ;
- **problème hors moteurs** (infra, outillage, environnement) : entrée
  complète uniquement dans le journal.

Pour chaque point consigné, chercher la littérature existante
(documentation officielle, blogs, forums, tickets JIRA et GitHub) et citer
les sources dans l'entrée, avec leur état à la date de recherche (ticket
ouvert, PR non fusionnée, version corrigée). Si rien n'est trouvé, le
dire explicitement dans l'entrée.

## Accès aux services des stacks docker

- Pour acceder à un service, tu dois passer par le host docker host.docker.internal