# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an Elasticsearch/NLP laboratory focused on two main functionalities:
1. **Web Crawling and Elasticsearch Indexing** - Tools for crawling web content and indexing it into Elasticsearch
2. **Named Entity Recognition (NER)** - Multiple NLP approaches for extracting named entities from text
3. **Keywords Extraction** - Tools for extracting keywords from text

The project supports French and English text processing and provides both command-line tools and a Flask web interface for testing NER models.

Codebase is organised by thematic family under `themes/` (`enrichment` = NER + Keywords today; `semantic_search` = interface stubs for upcoming KNN/hybrid/rerank work). Generic infrastructure (post-processing, ES indexer, helpers) lives under `shared/`.

## Key Architecture Components

### NER Processing Pipeline Module
- **Factory Pattern**: `themes/enrichment/ner/modules/nlp_ner/factory.py` - Central factory for creating NER processors
- **Base Class**: `themes/enrichment/ner/modules/nlp_ner/base_nlp_ner.py` - Abstract base class with common entity processing logic
- **Multiple Backends**: SpaCy, Transformers, Flair, SpaCy-LLM, and Elasticsearch NER models

### Keywords Extraction Pipeline Module
- **Factory Pattern**: `themes/enrichment/keywords/modules/nlp_keywords/factory.py` - Central factory for creating keyword extractors
- **Base Class**: `themes/enrichment/keywords/modules/nlp_keywords/base_nlp_keywords.py` - Abstract base class with common keyword processing logic
- **Multiple Backends**: KeyBERT, KeyLLM, TextRank, and SpaCy-based keyword extraction
- **KeyBERT Implementation**: `themes/enrichment/keywords/modules/nlp_keywords/keybert.py` - Traditional KeyBERT with transformer models
- **KeyLLM Implementation**: `themes/enrichment/keywords/modules/nlp_keywords/keyllm.py` - Enhanced LLM-powered keyword extraction with fallback

### Web Interface
- **Flask Shell**: `themes/enrichment/sample_web_app/app.py` - Registers the per-sub-theme blueprints
- **NER Blueprint**: `themes/enrichment/ner/web/ner_bp.py` - NER routes + in-memory model cache
- **Keywords Blueprint**: `themes/enrichment/keywords/web/keywords_bp.py` - Keywords routes + model cache
- **Caching System**: Models are lazy-loaded and cached inside each blueprint to avoid reloading

### Batch Processing
- **Post-Processing Script**: `themes/enrichment/ner/scripts/crawler_post_process_ner.py` - Batch processes JSON files for NER extraction
- **Output Formats**: JSON files or CSV summaries of entities
- **Error Handling**: Continues processing even when individual documents fail

## Critical rules to follow

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## Git
- Tu utilises git uniquement pour lire l'etat du repo et pour prendre connaissance de l'historique du projet
- Tu ne commites jamais

## Working Directives
- Use find-docs skill to fetch on Context7 the up-to-date framework/library documentation when external docs are required.
- Read `README.md` for developer workflows and command execution details before taking action.
- Read relevant project references in `docs/` when a task touches architecture or integrations.
- Avoid duplicating documentation across files; keep operational guidance in `README.md` and agent behavior in `AGENTS.md`.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.


<!-- code-review-graph MCP tools -->
## MCP Tools: code-review-graph

**IMPORTANT: This project has a knowledge graph. ALWAYS use the
code-review-graph MCP tools BEFORE using Grep/Glob/Read to explore
the codebase.** The graph is faster, cheaper (fewer tokens), and gives
you structural context (callers, dependents, test coverage) that file
scanning cannot.

### When to use graph tools FIRST

- **Exploring code**: `semantic_search_nodes` or `query_graph` instead of Grep
- **Understanding impact**: `get_impact_radius` instead of manually tracing imports
- **Code review**: `detect_changes` + `get_review_context` instead of reading entire files
- **Finding relationships**: `query_graph` with callers_of/callees_of/imports_of/tests_for
- **Architecture questions**: `get_architecture_overview` + `list_communities`

Fall back to Grep/Glob/Read **only** when the graph doesn't cover what you need.

### Key Tools

| Tool | Use when |
| ------ | ---------- |
| `detect_changes` | Reviewing code changes — gives risk-scored analysis |
| `get_review_context` | Need source snippets for review — token-efficient |
| `get_impact_radius` | Understanding blast radius of a change |
| `get_affected_flows` | Finding which execution paths are impacted |
| `query_graph` | Tracing callers, callees, imports, tests, dependencies |
| `semantic_search_nodes` | Finding functions/classes by name or keyword |
| `get_architecture_overview` | Understanding high-level codebase structure |
| `refactor_tool` | Planning renames, finding dead code |

### Workflow

1. The graph auto-updates on file changes (via hooks).
2. Use `detect_changes` for code review.
3. Use `get_affected_flows` to understand impact.
4. Use `query_graph` pattern="tests_for" to check coverage.
