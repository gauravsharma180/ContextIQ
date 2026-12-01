"""All SQL lives here. Services call these functions; routes never touch the ORM directly."""
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Chunk, Conversation, Document, Message, MessageSource, utcnow


# --- Documents ---------------------------------------------------------------
def get_document(db: Session, document_id: str) -> Document | None:
    return db.get(Document, document_id)


def get_document_by_sha(db: Session, sha256: str) -> Document | None:
    return db.scalar(select(Document).where(Document.sha256 == sha256))


def list_documents(db: Session) -> list[Document]:
    return list(db.scalars(select(Document).order_by(Document.created_at.desc())))


def list_stored_paths(db: Session) -> set[str]:
    return set(db.scalars(select(Document.stored_path)))


def replace_chunks(db: Session, document_id: str, chunks: list[Chunk]) -> None:
    db.execute(delete(Chunk).where(Chunk.document_id == document_id))
    db.add_all(chunks)


# --- Retrieval ---------------------------------------------------------------
@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    distance: float


def search_chunks(
    db: Session,
    query_embedding: list[float],
    top_k: int,
    embedding_model: str,
    document_ids: list[str] | None = None,
) -> list[RetrievedChunk]:
    """Cosine-distance nearest neighbours over ready documents that were indexed
    with the *current* embedding model (vectors from different models never mix)."""
    distance = Chunk.embedding.cosine_distance(query_embedding).label("distance")
    stmt = (
        select(Chunk, Document.filename, distance)
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.status == "ready", Document.embedding_model == embedding_model)
        .order_by(distance)
        .limit(top_k)
    )
    if document_ids:
        stmt = stmt.where(Chunk.document_id.in_(document_ids))
    rows = db.execute(stmt).all()
    return [
        RetrievedChunk(
            chunk_id=c.id,
            document_id=c.document_id,
            filename=filename,
            page_number=c.page_number,
            chunk_index=c.chunk_index,
            text=c.text,
            distance=float(dist),
        )
        for c, filename, dist in rows
    ]


# --- Conversations -----------------------------------------------------------
def create_conversation(db: Session, title: str) -> Conversation:
    conv = Conversation(title=title[:200] or "New conversation")
    db.add(conv)
    db.flush()
    return conv


def get_conversation(db: Session, conversation_id: str) -> Conversation | None:
    return db.get(Conversation, conversation_id)


def list_conversations(db: Session) -> list[tuple[Conversation, int]]:
    count = (
        select(func.count(Message.id))
        .where(Message.conversation_id == Conversation.id)
        .correlate(Conversation)
        .scalar_subquery()
    )
    stmt = select(Conversation, count).order_by(Conversation.updated_at.desc())
    return [(c, n) for c, n in db.execute(stmt).all()]


def get_messages(db: Session, conversation_id: str) -> list[Message]:
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .options(selectinload(Message.sources))
        .order_by(Message.created_at, Message.role.desc())
    )
    return list(db.scalars(stmt))


def recent_messages(db: Session, conversation_id: str, limit: int) -> list[Message]:
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    return list(reversed(list(db.scalars(stmt))))


def add_message(
    db: Session,
    conversation: Conversation,
    role: str,
    content: str,
    insufficient_evidence: bool = False,
    sources: list[MessageSource] | None = None,
) -> Message:
    msg = Message(
        conversation_id=conversation.id,
        role=role,
        content=content,
        insufficient_evidence=insufficient_evidence,
        created_at=utcnow(),
    )
    msg.sources = sources or []
    db.add(msg)
    conversation.updated_at = utcnow()
    db.flush()
    return msg
