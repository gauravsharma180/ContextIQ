from dataclasses import asdict

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import rag_service
from app.core.config import Settings, get_settings
from app.core.errors import NotFoundError
from app.db import repository
from app.db.session import get_db
from app.schemas.chat import (
    AskRequest,
    AskResponse,
    ConversationListOut,
    ConversationOut,
    MessageListOut,
    MessageOut,
    SourceOut,
)
from app.services.rag_service import RagService

router = APIRouter(tags=["chat"])


@router.post("/chat/ask", response_model=AskResponse)
def ask(
    body: AskRequest,
    svc: RagService = Depends(rag_service),
    settings: Settings = Depends(get_settings),
):
    result = svc.ask(
        question=body.question,
        conversation_id=body.conversation_id,
        document_ids=body.document_ids,
        top_k=body.top_k or settings.default_top_k,
        debug=body.debug,
    )
    return AskResponse(**asdict(result))


@router.get("/conversations", response_model=ConversationListOut)
def list_conversations(db: Session = Depends(get_db)):
    return ConversationListOut(
        conversations=[
            ConversationOut(
                id=c.id, title=c.title, created_at=c.created_at, updated_at=c.updated_at, message_count=n
            )
            for c, n in repository.list_conversations(db)
        ]
    )


@router.get("/conversations/{conversation_id}/messages", response_model=MessageListOut)
def get_messages(conversation_id: str, db: Session = Depends(get_db)):
    conv = repository.get_conversation(db, conversation_id)
    if conv is None:
        raise NotFoundError("Conversation not found.")
    messages = [
        MessageOut(
            id=m.id,
            role=m.role,
            content=m.content,
            insufficient_evidence=m.insufficient_evidence,
            created_at=m.created_at,
            sources=[
                SourceOut(
                    marker=s.marker,
                    document_id=s.document_id,
                    filename=s.document_name_snapshot,
                    page_number=s.page_number,
                    chunk_id=s.chunk_id,
                    excerpt=s.excerpt,
                    distance=s.distance,
                    cited=s.cited,
                )
                for s in m.sources
            ],
        )
        for m in repository.get_messages(db, conversation_id)
    ]
    return MessageListOut(conversation_id=conv.id, title=conv.title, messages=messages)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: str, db: Session = Depends(get_db)):
    conv = repository.get_conversation(db, conversation_id)
    if conv is None:
        raise NotFoundError("Conversation not found.")
    db.delete(conv)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
