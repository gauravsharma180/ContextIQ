"""Page-aware, paragraph-first chunking with sentence-level overlap.

Rules:
* A chunk never spans two pages, so every chunk has an exact page number.
* Paragraphs are packed whole when they fit; long paragraphs are split on
  sentence boundaries; a single giant sentence is split on words as a last resort.
* Consecutive chunks on a page share ~overlap_words of trailing sentences.
"""
import re
from dataclasses import dataclass

from app.services.pdf_service import PageText

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


@dataclass
class TextChunk:
    chunk_id: str
    document_id: str
    page_number: int
    chunk_index: int
    text: str

    @property
    def word_count(self) -> int:
        return len(self.text.split())


def make_chunk_id(document_id: str, page_number: int, chunk_index: int) -> str:
    return f"{document_id}:p{page_number}:c{chunk_index:02d}"


def _words(s: str) -> int:
    return len(s.split())


def _split_units(paragraph: str, size: int) -> list[str]:
    """Break a paragraph into units that are each <= size words."""
    if _words(paragraph) <= size:
        return [paragraph]
    units: list[str] = []
    for sentence in _SENTENCE_SPLIT.split(paragraph):
        sentence = sentence.strip()
        if not sentence:
            continue
        if _words(sentence) <= size:
            units.append(sentence)
        else:
            words = sentence.split()
            units.extend(" ".join(words[i : i + size]) for i in range(0, len(words), size))
    return units


def _overlap_tail(units: list[str], overlap: int) -> list[str]:
    """Trailing units totalling at most `overlap` words (sentence-aligned)."""
    tail: list[str] = []
    total = 0
    for unit in reversed(units):
        n = _words(unit)
        if total + n > overlap:
            break
        tail.insert(0, unit)
        total += n
    return tail


def chunk_page(page: PageText, document_id: str, size: int, overlap: int) -> list[TextChunk]:
    if overlap >= size:
        raise ValueError("overlap must be smaller than chunk size")

    units: list[str] = []
    for paragraph in page.paragraphs:
        units.extend(_split_units(paragraph, size))

    chunks: list[TextChunk] = []
    current: list[str] = []
    current_words = 0
    new_since_emit = False

    def emit() -> None:
        text = "\n".join(current).strip()
        if text:
            idx = len(chunks)
            chunks.append(
                TextChunk(
                    chunk_id=make_chunk_id(document_id, page.page_number, idx),
                    document_id=document_id,
                    page_number=page.page_number,
                    chunk_index=idx,
                    text=text,
                )
            )

    for unit in units:
        n = _words(unit)
        if current and current_words + n > size:
            emit()
            current = _overlap_tail(current, overlap)
            current_words = sum(_words(u) for u in current)
            # If the carried overlap plus this unit still doesn't fit, drop the overlap.
            if current_words + n > size:
                current, current_words = [], 0
            new_since_emit = False
        current.append(unit)
        current_words += n
        new_since_emit = True

    if current and new_since_emit:
        emit()
    return chunks


def chunk_document(
    pages: list[PageText], document_id: str, size: int, overlap: int
) -> list[TextChunk]:
    result: list[TextChunk] = []
    for page in pages:
        result.extend(chunk_page(page, document_id, size, overlap))
    return result
