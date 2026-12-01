"""Upload validation: size limit while streaming, content signature, safe names."""
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import BinaryIO

from app.core.errors import FileTooLargeError, UnsupportedFileError

PDF_MAGIC = b"%PDF-"
_READ_BLOCK = 1024 * 1024


@dataclass
class UploadedBytes:
    data: bytes
    sha256: str
    size: int


def read_upload_limited(stream: BinaryIO, max_bytes: int) -> UploadedBytes:
    """Read at most max_bytes (+1 to detect overflow) without loading huge files."""
    hasher = hashlib.sha256()
    parts: list[bytes] = []
    size = 0
    while True:
        block = stream.read(_READ_BLOCK)
        if not block:
            break
        size += len(block)
        if size > max_bytes:
            raise FileTooLargeError(
                f"File exceeds the {max_bytes // (1024 * 1024)} MB limit."
            )
        hasher.update(block)
        parts.append(block)
    if size == 0:
        raise UnsupportedFileError("The uploaded file is empty.")
    return UploadedBytes(data=b"".join(parts), sha256=hasher.hexdigest(), size=size)


def ensure_pdf_signature(data: bytes) -> None:
    """Check the real content, not the extension or the browser's MIME type.
    The PDF spec allows junk before the header, so look in the first 1 KB."""
    if PDF_MAGIC not in data[:1024]:
        raise UnsupportedFileError("Only PDF files are supported.")


def safe_display_name(filename: str | None) -> str:
    """Display-only name. Files are stored under generated ids, never this name."""
    name = (filename or "document.pdf").replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip() or "document.pdf"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name[:255]
