from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.db.session import ping_db
from app.services.container import get_embedder

router = APIRouter(tags=["health"])


@router.get("/health")
def health(settings: Settings = Depends(get_settings), embedder=Depends(get_embedder)):
    db_ok = ping_db()
    body = {
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "unavailable",
        "embedding_model": embedder.model_name,
        "llm_provider": settings.llm_provider,
        "llm_configured": settings.llm_provider != "gemini" or bool(settings.gemini_api_key),
        "chunker_version": settings.chunker_version,
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=body)
