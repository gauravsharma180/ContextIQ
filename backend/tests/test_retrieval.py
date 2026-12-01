"""Retrieval and indexing against real PostgreSQL + pgvector: HNSW index usage,
ranking, page-bounded chunks, similarity threshold and failure handling."""
import io
from pathlib import Path

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.core.errors import DependencyUnavailableError, NotFoundError
from app.db import repository
from app.db.models import Document, new_id
from app.db.session import get_db, get_engine
from app.services import vector_service
from app.services.container import get_embedder
from app.services.embedding_service import HashingEmbedder
from app.services.ingestion_service import DocumentService
from app.services.rag_service import FALLBACK_ANSWER, RagService

from tests.conftest import FOODFLOW_PAGES, upload


@pytest.fixture
def db():
    session = next(get_db())
    yield session
    session.close()


@pytest.fixture
def embedder():
    return get_embedder()


class BrokenQueryEmbedder(HashingEmbedder):
    """Indexes normally but crashes when embedding a question."""

    def embed_query(self, text):
        raise RuntimeError("tokenizer crashed")


# --- pgvector / HNSW -----------------------------------------------------------
def test_hnsw_cosine_index_exists_on_chunk_embeddings():
    with get_engine().connect() as conn:
        indexdef = conn.scalar(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_chunks_embedding_hnsw'")
        )
    assert indexdef is not None
    assert "USING hnsw" in indexdef
    assert "vector_cosine_ops" in indexdef


def test_nearest_neighbour_query_can_use_hnsw_index(client, foodflow_pdf, embedder):
    upload(client, foodflow_pdf)
    vec = "[" + ",".join(str(x) for x in embedder.embed_query("idempotency key")) + "]"
    with get_engine().connect() as conn:
        conn.execute(text("SET enable_seqscan = off"))
        plan = "\n".join(
            row[0]
            for row in conn.execute(
                text("EXPLAIN SELECT id FROM chunks ORDER BY embedding <=> CAST(:v AS vector) LIMIT 4"),
                {"v": vec},
            )
        )
    assert "ix_chunks_embedding_hnsw" in plan


def test_search_results_are_sorted_by_cosine_distance(client, foodflow_pdf, db, embedder):
    upload(client, foodflow_pdf)
    results = vector_service.search(db, embedder, "rider dispatch batches nearby orders", 10)
    distances = [r.distance for r in results]
    assert distances == sorted(distances)
    assert results[0].page_number == 3


def test_search_respects_top_k(client, foodflow_pdf, db, embedder):
    upload(client, foodflow_pdf)
    assert len(vector_service.search(db, embedder, "order", 1)) == 1
    assert len(vector_service.search(db, embedder, "order", 2)) == 2


def test_search_ignores_vectors_from_another_embedding_model(client, foodflow_pdf, db, embedder):
    doc_id = upload(client, foodflow_pdf).json()["id"]
    doc = db.get(Document, doc_id)
    doc.embedding_model = "some-other-model"
    db.commit()
    assert vector_service.search(db, embedder, "idempotency key", 4) == []


def test_search_skips_documents_that_are_not_ready(client, foodflow_pdf, db, embedder):
    doc_id = upload(client, foodflow_pdf).json()["id"]
    doc = db.get(Document, doc_id)
    doc.status = "failed"
    db.commit()
    assert vector_service.search(db, embedder, "idempotency key", 4) == []


def test_every_retrieved_chunk_is_bounded_to_one_page(client, foodflow_pdf, db, embedder):
    upload(client, foodflow_pdf)
    for r in vector_service.search(db, embedder, "order payment rider", 12):
        assert f":p{r.page_number}:" in r.chunk_id
        page_text = " ".join(FOODFLOW_PAGES[r.page_number - 1].split())
        assert " ".join(r.text.split()) in page_text


def test_query_embedding_failure_is_503(client, foodflow_pdf, db):
    upload(client, foodflow_pdf)
    broken = BrokenQueryEmbedder(get_settings().embedding_dim)
    with pytest.raises(DependencyUnavailableError):
        vector_service.search(db, broken, "idempotency key", 4)


# --- similarity threshold ------------------------------------------------------
def _rag(db, embedder, llm, **overrides):
    settings = get_settings().model_copy(update=overrides)
    return RagService(db, settings, embedder, llm)


def test_strict_threshold_skips_llm_entirely(client, foodflow_pdf, fake_llm, db, embedder):
    upload(client, foodflow_pdf)
    result = _rag(db, embedder, fake_llm, max_distance=0.0).ask(
        "How does checkout avoid duplicate orders?", None, None, 4
    )
    assert result.insufficient_evidence is True
    assert result.answer == FALLBACK_ANSWER
    assert result.sources == []
    assert fake_llm.calls == []


def test_chunk_exactly_at_threshold_counts_as_evidence(client, foodflow_pdf, fake_llm, db, embedder):
    upload(client, foodflow_pdf)
    question = "How does checkout avoid duplicate orders?"
    best = vector_service.search(db, embedder, question, 1)[0].distance
    result = _rag(db, embedder, fake_llm, max_distance=best).ask(question, None, None, 4)
    assert result.insufficient_evidence is False
    assert len(fake_llm.calls) == 1
    assert len(fake_llm.calls[0][1]) == 1  # only the chunk at the threshold was passed


def test_only_chunks_under_threshold_reach_the_llm(client, foodflow_pdf, fake_llm, db, embedder):
    upload(client, foodflow_pdf)
    question = "idempotency key unique constraint"
    limit = 0.8
    rag = _rag(db, embedder, fake_llm, max_distance=limit)
    result = rag.ask(question, None, None, 8, debug=True)
    passed = [r for r in result.retrieved if r.used_as_evidence]
    assert all(r.distance <= limit for r in passed)
    assert all(r.distance > limit for r in result.retrieved if not r.used_as_evidence)
    assert len(fake_llm.calls[0][1]) == len(passed)


def test_ask_rejects_document_that_is_not_ready(client, foodflow_pdf, db):
    doc_id = upload(client, foodflow_pdf).json()["id"]
    doc = db.get(Document, doc_id)
    doc.status = "processing"
    db.commit()
    r = client.post("/api/v1/chat/ask", json={"question": "What is FoodFlow?", "document_ids": [doc_id]})
    assert r.status_code == 422
    assert "not ready" in r.json()["detail"]


# --- indexing lifecycle --------------------------------------------------------


def test_recover_fails_interrupted_documents_and_keeps_their_files(client, foodflow_pdf, db, embedder):
    doc_id = upload(client, foodflow_pdf).json()["id"]
    doc = db.get(Document, doc_id)
    doc.status = "processing"
    db.commit()

    DocumentService(db, get_settings(), embedder).recover()

    db.refresh(doc)
    assert doc.status == "failed"
    assert "interrupted" in doc.error
    assert (Path(get_settings().upload_dir) / doc.stored_path).exists()


# --- startup upload sweep ------------------------------------------------------
@pytest.fixture
def sweep(db, embedder, tmp_path):
    """Run startup recovery against an upload folder private to this test."""
    settings = get_settings().model_copy(update={"upload_dir": tmp_path})
    return lambda: DocumentService(db, settings, embedder).recover()


def test_sweep_leaves_files_the_app_did_not_create(sweep, tmp_path):
    names = [
        "my_notes.docx",
        "report.pdf",
        "draft.tmp",
        f"{new_id()}.docx",
        f"{new_id()}.pdf.bak",
        f"copy-of-{new_id()}.pdf",
    ]
    for name in names:
        (tmp_path / name).write_bytes(b"important")

    sweep()

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(names)
    assert all((tmp_path / name).read_bytes() == b"important" for name in names)


def test_sweep_moves_orphan_pdf_aside_instead_of_deleting(sweep, tmp_path):
    name = f"{new_id()}.pdf"
    (tmp_path / name).write_bytes(b"%PDF-1.4 leftover")

    sweep()

    assert not (tmp_path / name).exists()
    assert (tmp_path / "orphaned" / name).read_bytes() == b"%PDF-1.4 leftover"


def test_sweep_against_an_empty_database_loses_no_pdfs(client, foodflow_pdf, db, embedder, tmp_path):
    """Pointing the app at a new or wrong database must not destroy uploads."""
    settings = get_settings().model_copy(update={"upload_dir": tmp_path})
    service = DocumentService(db, settings, embedder)
    doc, _ = service.upload("FoodFlow.pdf", io.BytesIO(foodflow_pdf))
    stored = doc.stored_path
    db.execute(text("TRUNCATE chunks, documents CASCADE"))
    db.commit()

    service.recover()

    assert (tmp_path / "orphaned" / stored).read_bytes() == foodflow_pdf


def test_sweep_removes_interrupted_temp_files(sweep, tmp_path):
    leftover = tmp_path / f"{new_id()}.tmp"
    leftover.write_bytes(b"%PDF-1.4 half written")

    sweep()

    assert not leftover.exists()
    assert not (tmp_path / "orphaned").exists()


def test_sweep_never_overwrites_an_earlier_orphan(sweep, tmp_path):
    name = f"{new_id()}.pdf"
    (tmp_path / name).write_bytes(b"first")
    sweep()
    (tmp_path / name).write_bytes(b"second")
    sweep()
    sweep()  # files already set aside stay where they are

    kept = sorted(p.read_bytes() for p in (tmp_path / "orphaned").iterdir())
    assert kept == [b"first", b"second"]


def test_sweep_failure_does_not_stop_startup(sweep, tmp_path):
    name = f"{new_id()}.pdf"
    (tmp_path / name).write_bytes(b"keep me")
    (tmp_path / "orphaned").write_bytes(b"a file where the folder should go")

    sweep()

    assert (tmp_path / name).read_bytes() == b"keep me"


def test_reindex_with_missing_file_is_404(client, foodflow_pdf, db, embedder):
    doc_id = upload(client, foodflow_pdf).json()["id"]
    stored = repository.get_document(db, doc_id).stored_path
    (Path(get_settings().upload_dir) / stored).unlink()
    with pytest.raises(NotFoundError):
        DocumentService(db, get_settings(), embedder).reindex(doc_id)
