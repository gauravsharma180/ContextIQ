"""PDF text extraction with page attribution (PyMuPDF)."""
import re
from dataclasses import dataclass, field

import pymupdf

from app.core.errors import FileTooLargeError, UnprocessableDocumentError, UnsupportedFileError

# Pages with fewer extracted characters than this count as "no text".
MIN_CHARS_PER_DOC = 20


@dataclass
class PageText:
    page_number: int  # 1-based, as a human reads it
    paragraphs: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(self.paragraphs)


@dataclass
class ExtractedPdf:
    page_count: int
    pages: list[PageText]


def clean_text(text: str) -> str:
    text = text.replace("\x00", "")  # Postgres TEXT rejects NUL bytes
    text = text.replace("­", "")  # soft hyphen
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join words hyphenated across lines
    text = re.sub(r"\s*\n\s*", " ", text)  # lines inside one block -> one paragraph
    text = re.sub(r"[ \t ]+", " ", text)
    return text.strip()


def _paragraphs(blocks: list) -> list[str]:
    """Rebuild paragraphs from layout blocks. Many generators emit one block per
    line, so consecutive blocks closer than ~half a line height are merged."""
    merged: list[list] = []  # [x0, y0, x1, y1, raw_text, line_height]
    for block in blocks:
        if len(block) >= 7 and block[6] != 0:  # image block
            continue
        x0, y0, x1, y1, raw = block[:5]
        if not raw.strip():
            continue
        lines = max(1, raw.rstrip("\n").count("\n") + 1)
        line_h = (y1 - y0) / lines
        if merged:
            prev = merged[-1]
            gap = y0 - prev[3]
            if -0.5 * line_h <= gap < 0.6 * min(line_h, prev[5]):
                prev[3] = max(prev[3], y1)
                prev[4] = prev[4].rstrip("\n") + "\n" + raw
                continue
        merged.append([x0, y0, x1, y1, raw, line_h])
    return [p for p in (clean_text(m[4]) for m in merged) if p]


def extract_pdf(data: bytes, max_pages: int) -> ExtractedPdf:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # malformed / not really a PDF
        raise UnsupportedFileError("The file could not be read as a PDF.") from exc

    with doc:
        if doc.needs_pass or doc.is_encrypted:
            raise UnprocessableDocumentError("Encrypted or password-protected PDFs are not supported.")
        if doc.page_count == 0:
            raise UnprocessableDocumentError("The PDF has no pages.")
        if doc.page_count > max_pages:
            raise FileTooLargeError(f"The PDF has {doc.page_count} pages; the limit is {max_pages}.")

        pages: list[PageText] = []
        total_chars = 0
        for index, page in enumerate(doc):
            paragraphs = _paragraphs(page.get_text("blocks", sort=True))
            total_chars += sum(len(p) for p in paragraphs)
            pages.append(PageText(page_number=index + 1, paragraphs=paragraphs))

        if total_chars < MIN_CHARS_PER_DOC:
            raise UnprocessableDocumentError(
                "No selectable text was found. This looks like a scanned PDF; "
                "OCR is not supported in this version."
            )
        return ExtractedPdf(page_count=doc.page_count, pages=pages)
