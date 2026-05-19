from pydantic import BaseModel, Field, validator
from typing import Optional, List, Dict, Any, Union
from datetime import datetime, timezone
from enum import Enum


class ItemStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    PENDING = "pending"


class ItemCategory(str, Enum):
    GENERAL = "general"
    NLP = "nlp"
    ELASTICSEARCH = "elasticsearch"
    CRAWLING = "crawling"


class BaseResponse(BaseModel):
    success: bool = True
    message: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ErrorResponse(BaseResponse):
    success: bool = False
    error_code: Optional[str] = None
    details: Optional[Dict[str, Any]] = None


class HealthResponse(BaseResponse):
    status: str = "healthy"
    version: str = "1.0.0"
    uptime_seconds: float


class PaginationInfo(BaseModel):
    page: int = Field(ge=1, description="Current page number")
    page_size: int = Field(ge=1, le=100, description="Items per page")
    total_items: int = Field(ge=0, description="Total number of items")
    total_pages: int = Field(ge=0, description="Total number of pages")
    has_next: bool = Field(description="Whether there are more pages")
    has_previous: bool = Field(description="Whether there are previous pages")


class ItemBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Item name")
    description: Optional[str] = Field(None, max_length=1000, description="Item description")
    category: ItemCategory = Field(default=ItemCategory.GENERAL, description="Item category")
    status: ItemStatus = Field(default=ItemStatus.ACTIVE, description="Item status")
    tags: List[str] = Field(default=[], description="List of tags")
    metadata: Dict[str, Any] = Field(default={}, description="Additional metadata")
    
    @validator('tags')
    def validate_tags(cls, v):
        if len(v) > 10:
            raise ValueError('Maximum 10 tags allowed')
        return [tag.strip().lower() for tag in v if tag.strip()]


class ItemCreate(ItemBase):
    pass


class ItemUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=1000)
    category: Optional[ItemCategory] = None
    status: Optional[ItemStatus] = None
    tags: Optional[List[str]] = None
    metadata: Optional[Dict[str, Any]] = None
    
    @validator('tags')
    def validate_tags(cls, v):
        if v is not None:
            if len(v) > 10:
                raise ValueError('Maximum 10 tags allowed')
            return [tag.strip().lower() for tag in v if tag.strip()]
        return v


class Item(ItemBase):
    id: int = Field(..., description="Unique item identifier")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Creation timestamp")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Last update timestamp")
    
    class Config:
        from_attributes = True


class ItemResponse(BaseResponse):
    data: Item


class ItemListResponse(BaseResponse):
    data: List[Item]
    pagination: PaginationInfo


class FileUploadRequest(BaseModel):
    filename: str = Field(..., description="Original filename")
    content_type: str = Field(..., description="MIME content type")
    description: Optional[str] = Field(None, max_length=500, description="File description")


class FileInfo(BaseModel):
    id: int = Field(..., description="File identifier")
    filename: str = Field(..., description="Original filename")
    content_type: str = Field(..., description="MIME content type")
    size: int = Field(..., description="File size in bytes")
    description: Optional[str] = None
    upload_date: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    download_count: int = Field(default=0, description="Number of downloads")


class FileUploadResponse(BaseResponse):
    data: FileInfo


class TokenRequest(BaseModel):
    username: str = Field(..., min_length=1, description="Username")
    password: str = Field(..., min_length=1, description="Password")


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Token expiration time in seconds")


class TokenResponse(BaseResponse):
    data: Token


class User(BaseModel):
    id: int
    username: str
    email: Optional[str] = None
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class NERRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=10000, description="Text to process")
    mode: str = Field(..., description="NER processing mode (spacy, transformers, flair)")
    model: str = Field(..., description="Model name to use")


class NERResponse(BaseResponse):
    data: Dict[str, Any] = Field(..., description="NER processing results")


class KeywordRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=10000, description="Text to process")
    mode: str = Field(..., description="Keyword extraction mode (keybert, textrank, spacy)")
    model: str = Field(..., description="Model name to use")
    score_threshold: Optional[float] = Field(None, ge=0, le=1, description="Minimum score threshold")


class KeywordResponse(BaseResponse):
    data: Dict[str, Any] = Field(..., description="Keyword extraction results")


class ValidationError(BaseModel):
    field: str
    message: str
    invalid_value: Any


class ValidationErrorResponse(ErrorResponse):
    error_code: str = "VALIDATION_ERROR"
    validation_errors: List[ValidationError]