from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.services.container import get_embedder, get_llm
from app.services.embedding_service import Embedder
from app.services.ingestion_service import DocumentService
from app.services.llm_service import LLMProvider
from app.services.rag_service import RagService


def document_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    embedder: Embedder = Depends(get_embedder),
) -> DocumentService:
    return DocumentService(db, settings, embedder)


def rag_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    embedder: Embedder = Depends(get_embedder),
    llm: LLMProvider = Depends(get_llm),
) -> RagService:
    return RagService(db, settings, embedder, llm)
