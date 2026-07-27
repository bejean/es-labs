"""FastAPI router for NER endpoints (enrichment:ner)."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from auth import get_current_user
from models import NERRequest, NERResponse, User

# Reuse the NER processing logic from the Flask blueprint to keep a single
# code path for the model cache.
from ner_bp import OPTIONS as NER_OPTIONS, process_ner

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/nlp", tags=["enrichment:ner"])


@router.post("/ner", response_model=NERResponse)
async def ner_endpoint(request: NERRequest, current_user: User = Depends(get_current_user)):
    """Process text with Named Entity Recognition."""
    try:
        result = process_ner(request.mode, request.model, request.text)
        return NERResponse(data=result, message="NER processing completed successfully")
    except Exception as e:
        logger.error(f"NER processing error: {e}")
        raise HTTPException(status_code=500, detail=f"NER processing failed: {e}")


@router.get("/config/ner")
async def get_ner_config(current_user: User = Depends(get_current_user)):
    """Return the available NER methods and models."""
    return JSONResponse(content=NER_OPTIONS)
