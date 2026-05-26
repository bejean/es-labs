"""Pydantic schemas for the semantic-search API."""
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


Mode = Literal["bm25", "bm25_rerank", "semantic", "hybrid"]
Lang = Literal["auto", "en", "fr"]


class SearchFilters(BaseModel):
    author: Optional[str] = None
    publication_date_from: Optional[str] = Field(None, description="ISO date, inclusive lower bound")
    publication_date_to: Optional[str] = Field(None, description="ISO date, inclusive upper bound")
    url_host: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    lang: Lang = "auto"
    mode: Mode = "hybrid"
    size: int = Field(10, ge=1, le=50)
    filters: Optional[SearchFilters] = None
    debug: bool = False


class SearchHit(BaseModel):
    id: str
    title: Optional[str] = None
    url: Optional[str] = None
    snippet: Optional[str] = None
    score: float
    publication_date: Optional[str] = None
    author: Optional[List[str]] = None


class SearchResponse(BaseModel):
    hits: List[SearchHit]
    total: int
    mode: Mode
    lang: str
    took_ms: int
    debug: Optional[Dict] = None
