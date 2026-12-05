"""Extract clean plain text from uploaded resume files (.pdf, .docx, .txt).

Every failure is surfaced as ResumeParseError with a human-readable message,
so the UI can show it without a stack trace.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import config

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}


class ResumeParseError(Exception):
    """Raised when a resume file cannot be read or contains no usable text."""


def extract_text(filename: str, data: bytes) -> str:
    """Return cleaned text from raw file bytes. Raises ResumeParseError on failure."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ResumeParseError(
            f"Unsupported file type '{ext or filename}'. Please upload a .pdf, .docx or .txt file."
        )
    if not data:
        raise ResumeParseError("The uploaded file is empty.")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ResumeParseError("File is larger than 10 MB. Please upload a smaller file.")

    try:
        if ext == ".pdf":
            raw = _parse_pdf(data)
        elif ext == ".docx":
            raw = _parse_docx(data)
        else:
            raw = _decode_text(data)
    except ResumeParseError:
        raise
    except Exception as exc:  # corrupt files, library quirks, etc.
        raise ResumeParseError(
            f"Could not read '{filename}' ({type(exc).__name__}: {exc}). "
            "The file may be corrupted - try re-exporting it, or paste the text instead."
        ) from exc

    text = clean_text(raw)
    if not text:
        hint = (
            " This PDF looks like a scanned image (no selectable text) - "
            "paste the text manually or run OCR first."
            if ext == ".pdf" else ""
        )
        raise ResumeParseError(f"No text could be extracted from '{filename}'.{hint}")
    return text


# --------------------------------------------------------------------------- #
# Format-specific readers
# --------------------------------------------------------------------------- #
def _parse_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ResumeParseError("PDF support needs 'pypdf' (pip install pypdf).") from exc

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        # Many PDFs are "encrypted" with an empty user password; try that first.
        if not reader.decrypt(""):
            raise ResumeParseError("This PDF is password-protected. Remove the password and retry.")

    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # one bad page shouldn't kill the whole resume
            pages.append(f"[Page {i} could not be read]")
    return "\n\n".join(pages)


def _parse_docx(data: bytes) -> str:
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise ResumeParseError("DOCX support needs 'python-docx' (pip install python-docx).") from exc

    doc = Document(io.BytesIO(data))
    lines: list[str] = []

    # Walk the body in document order so tables stay where they appear.
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                lines.append("")
                continue
            style = (para.style.name or "").lower() if para.style is not None else ""
            lines.append(f"- {text}" if style.startswith("list") else text)
        elif child.tag.endswith("}tbl"):
            table = Table(child, doc)
            for row in table.rows:
                cells, seen = [], set()
                for cell in row.cells:
                    if id(cell._tc) in seen:  # merged cells repeat; skip duplicates
                        continue
                    seen.add(id(cell._tc))
                    if cell.text.strip():
                        cells.append(cell.text.strip().replace("\n", " "))
                if cells:
                    lines.append(" | ".join(cells))
    return "\n".join(lines)


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Cleanup
# --------------------------------------------------------------------------- #
_LIGATURES = {"\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi", "\ufb04": "ffl"}
_BULLET_GLYPHS = re.compile(r"^[ \t]*[\u2022\u25cf\u25aa\u25e6\u2023\u00b7\u25a0\uf0b7\u2043]\s*", re.M)


def clean_text(text: str) -> str:
    """Normalise whitespace, ligatures and bullet glyphs for easier downstream matching."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    for bad, good in _LIGATURES.items():
        text = text.replace(bad, good)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)      # control chars
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)              # re-join hyphenated line breaks
    text = _BULLET_GLYPHS.sub("- ", text)                           # unify bullets as "- "
    text = re.sub(r"[ \t]+", " ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
