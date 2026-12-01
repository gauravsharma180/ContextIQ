from pathlib import Path

from app.core.config import get_settings
from tests.conftest import upload
from tests.pdf_factory import make_pdf

API = "/api/v1"


def ask(client, question, **kw):
    return client.post(f"{API}/chat/ask", json={"question": question, **kw})


# --- health ------------------------------------------------------------------
def test_health(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"
    assert r.json()["embedding_model"].startswith("hashing")


# --- upload ------------------------------------------------------------------
def test_upload_indexes_pdf(client, foodflow_pdf):
    r = upload(client, foodflow_pdf)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "ready"
    assert body["page_count"] == 3
    assert body["chunk_count"] >= 3
    assert body["filename"] == "FoodFlow_Architecture.pdf"
    assert body["duplicate"] is False
    stored = Path(get_settings().upload_dir) / f"{body['id']}.pdf"
    assert stored.exists()


def test_duplicate_upload_returns_existing(client, foodflow_pdf):
    first = upload(client, foodflow_pdf).json()
    r = upload(client, foodflow_pdf, name="copy.pdf")
    assert r.status_code == 200
    assert r.json()["id"] == first["id"] and r.json()["duplicate"] is True
    assert len(client.get(f"{API}/documents").json()["documents"]) == 1


def test_rejects_non_pdf_content_even_with_pdf_name(client):
    r = upload(client, b"PK\x03\x04 not a pdf", name="fake.pdf")
    assert r.status_code == 415
    assert r.json() == {"detail": "Only PDF files are supported."}


def test_rejects_oversized_file(client):
    r = upload(client, b"%PDF-" + b"0" * (1024 * 1024 + 10))
    assert r.status_code == 413


def test_rejects_scanned_pdf_and_leaves_nothing_behind(client):
    r = upload(client, make_pdf(["", ""]), name="scan.pdf")
    assert r.status_code == 422
    assert "OCR" in r.json()["detail"]
    assert client.get(f"{API}/documents").json()["documents"] == []
    assert list(Path(get_settings().upload_dir).glob("*.pdf")) == []


def test_rejects_encrypted_pdf(client):
    r = upload(client, make_pdf(["secret"], password="pw"))
    assert r.status_code == 422


def test_get_missing_document_404(client):
    r = client.get(f"{API}/documents/does-not-exist")
    assert r.status_code == 404 and r.json()["detail"] == "Document not found."


# --- ask ---------------------------------------------------------------------
def test_ask_returns_grounded_answer_with_citation(client, foodflow_pdf, fake_llm):
    doc = upload(client, foodflow_pdf).json()
    r = ask(client, "How does the idempotency key prevent a duplicate order at checkout?")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["insufficient_evidence"] is False
    assert "[1]" in body["answer"]
    cited = [s for s in body["sources"] if s["cited"]]
    assert cited and cited[0]["document_id"] == doc["id"]
    assert cited[0]["filename"] == "FoodFlow_Architecture.pdf"
    assert cited[0]["page_number"] == 2  # the checkout page
    assert "idempotency key" in cited[0]["excerpt"]
    # Passages handed to the LLM carry filename + page from the backend, not the LLM.
    passages = fake_llm.calls[0][1]
    assert passages[0].page_number == 2


def test_unsupported_question_returns_fallback_without_llm(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    r = ask(client, "zebra savanna migration quantum")
    body = r.json()
    assert body["insufficient_evidence"] is True
    assert body["answer"] == "I could not find this in the uploaded documents."
    assert body["sources"] == []
    assert fake_llm.calls == []


def test_llm_saying_insufficient_yields_fallback(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    fake_llm.mode = "insufficient"
    body = ask(client, "How does the idempotency key work at checkout?").json()
    assert body["insufficient_evidence"] is True and body["sources"] == []


def test_invented_citation_markers_are_removed(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    fake_llm.mode = "bad-marker"
    body = ask(client, "How does the idempotency key work at checkout?").json()
    assert "[1]" in body["answer"]
    import re

    valid = {s["marker"] for s in body["sources"]}
    used = {int(m) for m in re.findall(r"\[(\d+)\]", body["answer"])}
    assert used and used <= valid
    assert [s["marker"] for s in body["sources"] if s["cited"]] == [1]


def test_llm_unavailable_returns_503_and_persists_nothing(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    fake_llm.mode = "fail"
    r = ask(client, "How does the idempotency key work at checkout?")
    assert r.status_code == 503
    assert client.get(f"{API}/conversations").json()["conversations"] == []
    # documents are untouched
    assert client.get(f"{API}/documents").json()["documents"][0]["status"] == "ready"


def test_document_filter(client, foodflow_pdf, garden_pdf, fake_llm):
    food = upload(client, foodflow_pdf).json()
    garden = upload(client, garden_pdf, name="garden.pdf").json()
    body = ask(client, "How much sunlight do tomatoes need?", document_ids=[garden["id"]], debug=True).json()
    assert {r["document_id"] for r in body["retrieved"]} == {garden["id"]}
    body = ask(client, "How much sunlight do tomatoes need?", document_ids=[food["id"]], debug=True).json()
    assert {r["document_id"] for r in body["retrieved"]} <= {food["id"]}


def test_ask_with_unknown_document_404(client):
    r = ask(client, "anything", document_ids=["nope"])
    assert r.status_code == 404


def test_ask_validation(client):
    assert ask(client, "   ").status_code == 422
    assert ask(client, "ok", top_k=99).status_code == 422
    assert ask(client, "ok", conversation_id="missing").status_code == 404


def test_debug_returns_raw_retrieval(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    body = ask(client, "rider dispatch batching", debug=True, top_k=3).json()
    assert len(body["retrieved"]) == 3
    distances = [r["distance"] for r in body["retrieved"]]
    assert distances == sorted(distances)
    assert "retrieval" in body["timings_ms"]


# --- conversations -----------------------------------------------------------
def test_conversation_history_persists_with_citations(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    first = ask(client, "How does the idempotency key prevent duplicate orders?").json()
    conv_id = first["conversation_id"]
    second = ask(client, "And what about riders?", conversation_id=conv_id).json()
    assert second["conversation_id"] == conv_id
    # follow-up got conversation history
    assert fake_llm.calls[-1][2][0].content.startswith("How does the idempotency")

    convs = client.get(f"{API}/conversations").json()["conversations"]
    assert len(convs) == 1 and convs[0]["message_count"] == 4
    assert convs[0]["title"].startswith("How does the idempotency key")

    msgs = client.get(f"{API}/conversations/{conv_id}/messages").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[1]["sources"] and msgs[1]["sources"][0]["filename"] == "FoodFlow_Architecture.pdf"


def test_missing_conversation_404(client):
    assert client.get(f"{API}/conversations/nope/messages").status_code == 404


def test_delete_conversation(client, foodflow_pdf, fake_llm):
    upload(client, foodflow_pdf)
    conv = ask(client, "idempotency key checkout").json()["conversation_id"]
    assert client.delete(f"{API}/conversations/{conv}").status_code == 204
    assert client.get(f"{API}/conversations/{conv}/messages").status_code == 404


# --- delete / lifecycle ------------------------------------------------------
def test_delete_removes_vectors_file_and_keeps_citation_snapshots(client, foodflow_pdf, fake_llm):
    doc = upload(client, foodflow_pdf).json()
    first = ask(client, "How does the idempotency key prevent duplicate orders?").json()
    assert first["sources"]

    assert client.delete(f"{API}/documents/{doc['id']}").status_code == 204
    assert client.get(f"{API}/documents/{doc['id']}").status_code == 404
    assert not (Path(get_settings().upload_dir) / f"{doc['id']}.pdf").exists()

    after = ask(client, "How does the idempotency key prevent duplicate orders?", debug=True).json()
    assert after["retrieved"] == [] and after["insufficient_evidence"] is True

    msgs = client.get(f"{API}/conversations/{first['conversation_id']}/messages").json()["messages"]
    snap = msgs[1]["sources"][0]
    assert snap["document_id"] is None and snap["filename"] == "FoodFlow_Architecture.pdf"

    assert client.delete(f"{API}/documents/{doc['id']}").status_code == 404


def test_reindex(client, foodflow_pdf):
    doc = upload(client, foodflow_pdf).json()
    r = client.post(f"{API}/documents/{doc['id']}/reindex")
    assert r.status_code == 200 and r.json()["chunk_count"] == doc["chunk_count"]


def test_data_survives_app_restart(foodflow_pdf, fake_llm):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c1:
        doc = upload(c1, foodflow_pdf).json()
        conv = ask(c1, "idempotency key checkout").json()["conversation_id"]
    with TestClient(app) as c2:  # lifespan runs again (init_db + recover)
        assert c2.get(f"{API}/documents/{doc['id']}").json()["status"] == "ready"
        assert len(c2.get(f"{API}/conversations/{conv}/messages").json()["messages"]) == 2
        assert ask(c2, "idempotency key checkout", debug=True).json()["retrieved"]
