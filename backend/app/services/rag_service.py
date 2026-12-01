"""Question answering: retrieve -> evidence check -> generate -> validate citations -> persist."""
import logging
import re
import time
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import NotFoundError, UnprocessableDocumentError
from app.db import repository
from app.db.models import MessageSource
from app.services import vector_service
from app.services.embedding_service import Embedder
from app.services.llm_service import INSUFFICIENT_TOKEN, HistoryTurn, LLMProvider, Passage
from app.utils.markdown_code import code_ranges, in_ranges

log = logging.getLogger(__name__)

FALLBACK_ANSWER = "I could not find this in the uploaded documents."
# One or more adjacent markers, such as [1], [1, 2] or [1][2].
_MARKERS = re.compile(r"(?P<space>[ \t]*)(?P<markers>(?:\[\d+(?:\s*,\s*\d+)*\])+)")


@dataclass
class SourceResult:
    marker: int
    document_id: str | None
    filename: str
    page_number: int | None
    chunk_id: str
    excerpt: str
    distance: float | None
    cited: bool


@dataclass
class RetrievedResult:
    chunk_id: str
    document_id: str
    filename: str
    page_number: int
    text: str
    distance: float
    used_as_evidence: bool


@dataclass
class AskResult:
    conversation_id: str
    message_id: str
    answer: str
    insufficient_evidence: bool
    sources: list[SourceResult]
    retrieved: list[RetrievedResult] | None = None
    timings_ms: dict[str, float] = field(default_factory=dict)


def validate_citations(answer: str, valid_markers: set[int]) -> tuple[str, set[int]]:
    """Drop markers that don't point at a supplied passage; normalise [1, 2] -> [1][2].
    Code is left exactly as written. Returns the cleaned answer and the set of
    markers actually cited."""
    cited: set[int] = set()
    code = code_ranges(answer)

    def repl(match: re.Match) -> str:
        if in_ranges(match.start("markers"), code):
            return match.group(0)  # e.g. items[0]
        nums = [int(n) for n in re.findall(r"\d+", match["markers"])]
        keep = [n for n in nums if n in valid_markers]
        cited.update(keep)
        if keep:
            return match["space"] + "".join(f"[{n}]" for n in keep)
        # Everything was removed: also drop the space before it, unless that
        # would join two words. `following` is "" at the end of the answer.
        following = match.string[match.end() : match.end() + 1]
        return "" if following in " \t\r\n.,;:!?)" else match["space"]

    return _MARKERS.sub(repl, answer).strip(), cited


def retrieval_query(question: str, history: list[HistoryTurn]) -> str:
    """Short follow-ups ("what about retries?") retrieve poorly on their own,
    so prefix the previous user question for context."""
    if len(question.split()) < 8:
        previous = [t.content for t in history if t.role == "user"]
        if previous:
            return f"{previous[-1]} {question}"
    return question


class RagService:
    def __init__(self, db: Session, settings: Settings, embedder: Embedder, llm: LLMProvider):
        self.db = db
        self.settings = settings
        self.embedder = embedder
        self.llm = llm

    def _check_documents(self, document_ids: list[str]) -> None:
        for doc_id in document_ids:
            doc = repository.get_document(self.db, doc_id)
            if doc is None:
                raise NotFoundError(f"Document not found: {doc_id}")
            if doc.status != "ready":
                raise UnprocessableDocumentError(f"Document '{doc.filename}' is not ready ({doc.status}).")

    def ask(
        self,
        question: str,
        conversation_id: str | None,
        document_ids: list[str] | None,
        top_k: int,
        debug: bool = False,
    ) -> AskResult:
        timings: dict[str, float] = {}
        question = question.strip()
        document_ids = list(dict.fromkeys(document_ids or []))  # dedupe, keep order
        if document_ids:
            self._check_documents(document_ids)

        if conversation_id:
            conversation = repository.get_conversation(self.db, conversation_id)
            if conversation is None:
                raise NotFoundError("Conversation not found.")
            history = [
                HistoryTurn(m.role, m.content)
                for m in repository.recent_messages(self.db, conversation.id, self.settings.history_turns * 2)
            ]
        else:
            conversation = None
            history = []

        # 1. Retrieve
        t0 = time.perf_counter()
        retrieved = vector_service.search(
            self.db, self.embedder, retrieval_query(question, history), top_k, document_ids or None
        )
        timings["retrieval"] = round((time.perf_counter() - t0) * 1000, 1)
        evidence = [r for r in retrieved if r.distance <= self.settings.max_distance]
        log.info(
            "retrieved=%d evidence=%d best=%.3f",
            len(retrieved), len(evidence), retrieved[0].distance if retrieved else -1,
        )

        # 2. Generate (only when there is evidence)
        insufficient = False
        sources: list[SourceResult] = []
        if not evidence:
            answer, insufficient = FALLBACK_ANSWER, True
        else:
            passages = [
                Passage(marker=i + 1, filename=r.filename, page_number=r.page_number, text=r.text)
                for i, r in enumerate(evidence)
            ]
            t1 = time.perf_counter()
            raw = self.llm.generate(question, passages, history)  # may raise 503; nothing persisted yet
            timings["generation"] = round((time.perf_counter() - t1) * 1000, 1)

            if raw.strip().upper().startswith(INSUFFICIENT_TOKEN):
                answer, insufficient = FALLBACK_ANSWER, True
            else:
                answer, cited = validate_citations(raw, {p.marker for p in passages})
                sources = [
                    SourceResult(
                        marker=i + 1,
                        document_id=r.document_id,
                        filename=r.filename,
                        page_number=r.page_number,
                        chunk_id=r.chunk_id,
                        excerpt=r.text,
                        distance=round(r.distance, 4),
                        cited=(i + 1) in cited,
                    )
                    for i, r in enumerate(evidence)
                ]

        # 3. Persist question, answer and citation snapshots in one transaction
        if conversation is None:
            conversation = repository.create_conversation(self.db, _title(question))
        repository.add_message(self.db, conversation, "user", question)
        assistant = repository.add_message(
            self.db,
            conversation,
            "assistant",
            answer,
            insufficient_evidence=insufficient,
            sources=[
                MessageSource(
                    marker=s.marker,
                    cited=s.cited,
                    document_id=s.document_id,
                    document_name_snapshot=s.filename,
                    chunk_id=s.chunk_id,
                    page_number=s.page_number,
                    excerpt=s.excerpt,
                    distance=s.distance,
                )
                for s in sources
            ],
        )
        self.db.commit()

        debug_rows = None
        if debug:
            evidence_ids = {r.chunk_id for r in evidence}
            debug_rows = [
                RetrievedResult(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    filename=r.filename,
                    page_number=r.page_number,
                    text=r.text,
                    distance=round(r.distance, 4),
                    used_as_evidence=r.chunk_id in evidence_ids,
                )
                for r in retrieved
            ]

        return AskResult(
            conversation_id=conversation.id,
            message_id=assistant.id,
            answer=answer,
            insufficient_evidence=insufficient,
            sources=sources,
            retrieved=debug_rows,
            timings_ms=timings,
        )


def _title(question: str) -> str:
    q = " ".join(question.split())
    return q if len(q) <= 80 else q[:77].rstrip() + "..."
