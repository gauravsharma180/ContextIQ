from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    status: Literal["processing", "ready", "failed"]
    error: str | None = None
    page_count: int
    chunk_count: int
    size_bytes: int
    embedding_model: str
    chunker_version: str
    created_at: datetime
    indexed_at: datetime | None = None


class DocumentUploadOut(DocumentOut):
    duplicate: bool = False


class DocumentListOut(BaseModel):
    documents: list[DocumentOut]
