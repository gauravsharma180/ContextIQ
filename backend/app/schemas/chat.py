from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=50)
    top_k: int | None = Field(default=None, ge=1, le=12)
    debug: bool = False

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question must not be blank")
        return v


class SourceOut(BaseModel):
    marker: int
    document_id: str | None
    filename: str
    page_number: int | None
    chunk_id: str
    excerpt: str
    distance: float | None
    cited: bool


class RetrievedChunkOut(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    page_number: int
    text: str
    distance: float
    used_as_evidence: bool


class AskResponse(BaseModel):
    conversation_id: str
    message_id: str
    answer: str
    insufficient_evidence: bool
    sources: list[SourceOut]
    retrieved: list[RetrievedChunkOut] | None = None
    timings_ms: dict[str, float] = Field(default_factory=dict)


class ConversationOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int


class ConversationListOut(BaseModel):
    conversations: list[ConversationOut]


class MessageOut(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    insufficient_evidence: bool
    created_at: datetime
    sources: list[SourceOut]


class MessageListOut(BaseModel):
    conversation_id: str
    title: str
    messages: list[MessageOut]
