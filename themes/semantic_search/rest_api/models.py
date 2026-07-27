"""Pydantic schemas for the semantic-search API."""
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


Mode = Literal["bm25", "bm25_rerank", "semantic", "hybrid", "hybrid_rerank"]
Lang = Literal["auto", "en", "fr"]


class SearchFilters(BaseModel):
    author: Optional[List[str]] = None
    url_host: Optional[List[str]] = None
    years: Optional[List[int]] = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    lang: Lang = "auto"
    mode: Mode = "hybrid"
    size: int = Field(10, ge=1)
    filters: Optional[SearchFilters] = None
    index: Optional[str] = None
    debug: bool = False


class SearchHit(BaseModel):
    id: str
    title: Optional[str] = None
    url: Optional[str] = None
    snippet: Optional[str] = None
    score: float
    publication_date: Optional[str] = None
    author: Optional[List[str]] = None
    # Passages of body_semantic that made the doc rank (semantic highlighter).
    semantic_snippets: List[str] = []
    # Cross-encoder relevance of the query vs this hit (null if unavailable).
    rerank_score: Optional[float] = None


class SearchResponse(BaseModel):
    hits: List[SearchHit]
    total: int
    mode: Mode
    lang: str
    took_ms: int
    debug: Optional[Dict] = None


class MarkSemanticRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    lang: Lang = "auto"
    snippets: List[str] = Field(..., max_length=20)


class MarkSemanticResponse(BaseModel):
    snippets: List[str]


class RagRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    lang: Lang = "auto"
    retrieval_mode: Mode = "hybrid_rerank"
    size: int = Field(5, ge=1)
    filters: Optional[SearchFilters] = None
    index: Optional[str] = None
    instruction: Optional[str] = Field(None, max_length=2000)
    system_prompt: Optional[str] = Field(None, max_length=4000)
    model: Optional[str] = Field(None, max_length=128)
    server: Optional[str] = Field(None, max_length=64)
    debug: bool = False


class Citation(BaseModel):
    n: int
    id: str
    title: Optional[str] = None
    url: Optional[str] = None
    score: float
    snippet: Optional[str] = None


class RagResponse(BaseModel):
    answer: str
    citations: List[Citation]
    retrieval_mode: Mode
    lang: str
    took_ms: int
    model: str
    debug: Optional[Dict] = None


class FacetsRequest(BaseModel):
    query: Optional[str] = Field(None, max_length=2000)
    lang: Lang = "auto"
    filters: Optional[SearchFilters] = None
    index: Optional[str] = None


class FacetBucket(BaseModel):
    key: str
    doc_count: int


class YearBucket(BaseModel):
    year: int
    doc_count: int


class FacetsResponse(BaseModel):
    author: List[FacetBucket]
    url_host: List[FacetBucket]
    years: List[YearBucket]
    lang: str
