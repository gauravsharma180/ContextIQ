"""REST contract: document and conversation management, error envelopes, health."""
from tests.conftest import upload


def test_delete_missing_conversation_is_404(client):
    r = client.delete("/api/v1/conversations/does-not-exist")
    assert r.status_code == 404
    assert r.json() == {"detail": "Conversation not found."}


def test_conversations_listed_newest_first_with_counts(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    a = client.post("/api/v1/chat/ask", json={"question": "What is FoodFlow?"}).json()
    b = client.post("/api/v1/chat/ask", json={"question": "How are riders dispatched?"}).json()
    client.post(
        "/api/v1/chat/ask", json={"question": "And payments?", "conversation_id": a["conversation_id"]}
    )
    convs = client.get("/api/v1/conversations").json()["conversations"]
    assert [c["id"] for c in convs] == [a["conversation_id"], b["conversation_id"]]
    assert [c["message_count"] for c in convs] == [4, 2]


def test_health_reports_degraded_when_database_is_down(client, monkeypatch):
    from app.db import session

    def no_db():
        raise OSError("connection refused")

    monkeypatch.setattr(session, "get_engine", no_db)
    r = client.get("/api/v1/health")
    assert r.status_code == 503
    assert r.json()["database"] == "unavailable"


# --- document management -------------------------------------------------------


def test_get_document_returns_index_metadata(client, foodflow_pdf):
    doc_id = upload(client, foodflow_pdf).json()["id"]
    body = client.get(f"/api/v1/documents/{doc_id}").json()
    assert body["status"] == "ready"
    assert body["page_count"] == 3
    assert body["chunk_count"] >= 3
    assert body["embedding_model"].startswith("hashing")


def test_deleted_document_is_gone(client, foodflow_pdf):
    doc_id = upload(client, foodflow_pdf).json()["id"]
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 404


def test_reindex_produces_the_same_chunk_ids(client, foodflow_pdf):
    from app.db.models import Chunk
    from app.db.session import get_db
    from sqlalchemy import select

    doc_id = upload(client, foodflow_pdf).json()["id"]
    db = next(get_db())
    try:
        before = set(db.scalars(select(Chunk.id).where(Chunk.document_id == doc_id)))
        assert client.post(f"/api/v1/documents/{doc_id}/reindex").status_code == 200
        db.expire_all()
        after = set(db.scalars(select(Chunk.id).where(Chunk.document_id == doc_id)))
    finally:
        db.close()
    assert before == after


# --- chat contract -------------------------------------------------------------
def test_fallback_answer_is_persisted_with_insufficient_flag(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    fake_llm.mode = "insufficient"
    body = client.post("/api/v1/chat/ask", json={"question": "How does checkout avoid duplicate orders?"}).json()
    messages = client.get(f"/api/v1/conversations/{body['conversation_id']}/messages").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["insufficient_evidence"] is True
    assert messages[1]["sources"] == []


def test_transcript_replays_sources_in_marker_order(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    body = client.post(
        "/api/v1/chat/ask", json={"question": "order payment rider dispatch", "top_k": 6}
    ).json()
    messages = client.get(f"/api/v1/conversations/{body['conversation_id']}/messages").json()["messages"]
    replayed = messages[1]["sources"]
    assert [s["marker"] for s in replayed] == sorted(s["marker"] for s in replayed)
    assert [s["chunk_id"] for s in replayed] == [s["chunk_id"] for s in body["sources"]]
