"""Vector storage and similarity search on PostgreSQL + pgvector."""
import logging

from sqlalchemy.orm import Session

from app.core.errors import DependencyUnavailableError
from app.db import repository
from app.db.models import Chunk
from app.services.chunk_service import TextChunk
from app.services.embedding_service import Embedder

log = logging.getLogger(__name__)


def build_chunk_rows(chunks: list[TextChunk], embedder: Embedder, batch_size: int = 64) -> list[Chunk]:
    """Embed chunk texts (same model as queries) and build ORM rows."""
    rows: list[Chunk] = []
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        try:
            vectors = embedder.embed_documents([c.text for c in batch])
        except DependencyUnavailableError:
            raise
        except Exception as exc:
            raise DependencyUnavailableError("Embedding failed while indexing the document.") from exc
        for chunk, vector in zip(batch, vectors):
            rows.append(
                Chunk(
                    id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                    word_count=chunk.word_count,
                    embedding=vector,
                )
            )
    return rows


def search(
    db: Session,
    embedder: Embedder,
    query: str,
    top_k: int,
    document_ids: list[str] | None = None,
) -> list[repository.RetrievedChunk]:
    try:
        query_vector = embedder.embed_query(query)
    except DependencyUnavailableError:
        raise
    except Exception as exc:
        raise DependencyUnavailableError("Embedding the question failed.") from exc
    return repository.search_chunks(
        db, query_vector, top_k, embedder.model_name, document_ids=document_ids
    )
