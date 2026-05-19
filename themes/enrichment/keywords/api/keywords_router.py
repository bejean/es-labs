"""FastAPI router for Keyword extraction endpoints (enrichment:keywords)."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from auth import get_current_user
from models import KeywordRequest, KeywordResponse, User

# Reuse the keywords processing logic (and model cache) from the Flask blueprint.
from keywords_bp import OPTIONS as KEYWORDS_OPTIONS, process_keywords

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/nlp", tags=["enrichment:keywords"])


@router.post("/keywords", response_model=KeywordResponse)
async def keywords_endpoint(
    request: KeywordRequest,
    current_user: User = Depends(get_current_user),
):
    """Process text with keyword extraction."""
    try:
        result = process_keywords(
            request.mode,
            request.model,
            request.text,
            request.score_threshold,
        )
        return KeywordResponse(data=result, message="Keyword extraction completed successfully")
    except Exception as e:
        logger.error(f"Keyword processing error: {e}")
        raise HTTPException(status_code=500, detail=f"Keyword processing failed: {e}")


@router.get("/config/keyword")
async def get_keywords_config(current_user: User = Depends(get_current_user)):
    """Return the available keyword-extraction methods and models."""
    return JSONResponse(content=KEYWORDS_OPTIONS)
