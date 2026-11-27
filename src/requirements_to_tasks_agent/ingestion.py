"""Bounded normalization and ingestion of local UTF-8 text."""

import hashlib
import unicodedata
from pathlib import PurePath

from .errors import AppError
from .schemas import Source

MAX_BYTES = 256 * 1024
MAX_CHARACTERS = 60_000
MAX_LINES = 2_000
MAX_REQUIREMENTS = 100
BOUNDS = {
    "bytes": MAX_BYTES,
    "characters": MAX_CHARACTERS,
    "lines": MAX_LINES,
    "requirements": MAX_REQUIREMENTS,
}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ingest(
    text: str | bytes, filename: str = "document.md", revision_id: str = "rev-0001"
) -> Source:
    filename = PurePath(filename.replace("\\", "/")).name
    if PurePath(filename).suffix.lower() not in {".md", ".txt"}:
        raise AppError("UNSUPPORTED_FILE", "Upload a .txt or .md document.", 415)
    try:
        raw = text.encode("utf-8") if isinstance(text, str) else text
        if len(raw) > MAX_BYTES:
            raise AppError("INPUT_TOO_LARGE", "The source exceeds the 256 KiB limit.", 413)
        normalized = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeError as error:
        raise AppError("INVALID_ENCODING", "The document must use UTF-8 text.", 415) from error
    if any(unicodedata.category(char) == "Cc" and char not in "\t\n" for char in normalized):
        raise AppError("UNSUPPORTED_FILE", "The document contains binary control characters.", 415)
    if len(normalized) > MAX_CHARACTERS:
        raise AppError("INPUT_TOO_LARGE", "The source exceeds 60,000 characters.", 413)
    if normalized.count("\n") + 1 > MAX_LINES:
        raise AppError("INPUT_TOO_LARGE", "The source exceeds 2,000 lines.", 413)
    if not normalized.strip():
        raise AppError("EMPTY_SOURCE", "Paste or upload a document with meaningful text.")
    display = "".join(char for char in filename if unicodedata.category(char) != "Cc")[:250]
    return Source(
        revision_id=revision_id, filename=display, text=normalized, sha256=digest(normalized)
    )
