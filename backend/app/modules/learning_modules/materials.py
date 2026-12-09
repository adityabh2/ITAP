"""Learning-material file checks and text extraction (PDF, TXT, MD, DOCX).

Files are validated by extension *and* content (PDF magic bytes, DOCX zip structure, UTF-8 text) and capped at
MAX_MATERIAL_BYTES. Text is extracted once at upload and stored on the material row; source-based question
generation reads it from there, never from the file.
"""
import io
import re
import zipfile
from typing import NamedTuple

from fastapi import HTTPException

MAX_MATERIAL_BYTES = 20 * 1024 * 1024
MAX_DOCX_UNPACKED_BYTES = 100 * 1024 * 1024  # zip-bomb guard: total declared uncompressed size of a DOCX
MAX_DOCX_MEMBERS = 2000  # zip-bomb guard: number of archive members
MAX_DOCX_XML_BYTES = 30 * 1024 * 1024  # word/document.xml is read at most this far when extracting
MAX_PDF_PAGES = 1000  # text is extracted from at most this many pages
MAX_EXTRACTED_CHARS = 500_000  # stored text cap per material
ALLOWED = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def extension(filename: str) -> str:
    name = (filename or "").lower().strip()
    return name[name.rfind("."):] if "." in name else ""


def validate_file(filename: str, data: bytes) -> str:
    """Returns the canonical content type, or raises 413/422."""
    ext = extension(filename)
    if ext not in ALLOWED:
        raise HTTPException(422, "Only PDF, TXT, MD and DOCX files can be uploaded")
    if not data:
        raise HTTPException(422, "The file is empty")
    if len(data) > MAX_MATERIAL_BYTES:
        raise HTTPException(413, "Files can be at most 20 MB")
    if ext == ".pdf" and not data.lstrip()[:5].startswith(b"%PDF"):
        raise HTTPException(422, "This file is not a valid PDF")
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise HTTPException(422, "This file is not a valid DOCX document")
                infos = z.infolist()
                if len(infos) > MAX_DOCX_MEMBERS or sum(i.file_size for i in infos) > MAX_DOCX_UNPACKED_BYTES:
                    raise HTTPException(422, "This DOCX document is too large when unpacked")
        except zipfile.BadZipFile:
            raise HTTPException(422, "This file is not a valid DOCX document") from None
    if ext in (".txt", ".md"):
        if b"\x00" in data[:4096]:
            raise HTTPException(422, "Text files must contain plain text")
    return ALLOWED[ext]


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()[:MAX_EXTRACTED_CHARS]


class Extracted(NamedTuple):
    """What came out of a document: its text, its headings ({level, text}) and, when nothing usable came out, why."""
    text: str
    headings: list[dict]
    error: str | None


SCANNED = "No selectable text — this looks like a scanned PDF"
ENCRYPTED = "This PDF is password-protected"
EMPTY = "The file is empty"
TOO_LARGE = "The document is too large to read safely"
_MD_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")


def _damaged(ext: str) -> str:
    return f"The file is damaged or not a real {ext.lstrip('.').upper()} file"


def _pdf_outline(reader, out: list[dict], items, level: int = 1) -> None:
    for item in items or []:
        if isinstance(item, list):
            _pdf_outline(reader, out, item, level + 1)
        elif level <= 3 and getattr(item, "title", None):
            out.append({"level": level, "text": str(item.title).strip()})


def extract(filename: str, data: bytes) -> Extracted:
    """Text and headings of a document, or the honest reason none came out. Never raises for a bad document."""
    ext = extension(filename)
    headings: list[dict] = []
    try:
        if ext in (".txt", ".md"):
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("latin-1")
            if ext == ".md":
                for line in text.splitlines():
                    m = _MD_HEADING.match(line)
                    if m:
                        headings.append({"level": len(m.group(1)), "text": m.group(2).strip()})
                text = "\n".join(re.sub(r"^#{1,6}\s+", "", ln) for ln in text.splitlines())
        elif ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                try:
                    if not reader.decrypt(""):
                        return Extracted("", [], ENCRYPTED)
                except Exception:  # noqa: BLE001 - unsupported encryption is still "locked"
                    return Extracted("", [], ENCRYPTED)
            parts, size = [], 0
            for i, page in enumerate(reader.pages):
                if i >= MAX_PDF_PAGES or size > MAX_EXTRACTED_CHARS:
                    break
                t = page.extract_text() or ""
                parts.append(t)
                size += len(t)
            text = "\n\n".join(parts)
            try:
                _pdf_outline(reader, headings, reader.outline)
            except Exception:  # noqa: BLE001 - a broken outline only loses heading suggestions
                headings = []
            if not text.strip():
                return Extracted("", [], SCANNED)
        elif ext == ".docx":
            import docx
            with zipfile.ZipFile(io.BytesIO(data)) as z:  # re-check before python-docx inflates anything
                infos = z.infolist()
                if len(infos) > MAX_DOCX_MEMBERS or sum(i.file_size for i in infos) > MAX_DOCX_UNPACKED_BYTES:
                    return Extracted("", [], TOO_LARGE)
                with z.open("word/document.xml") as fh:  # declared sizes can lie: read the real stream, capped
                    if len(fh.read(MAX_DOCX_XML_BYTES + 1)) > MAX_DOCX_XML_BYTES:
                        return Extracted("", [], TOO_LARGE)
            d = docx.Document(io.BytesIO(data))
            parts = []
            for p in d.paragraphs:
                parts.append(p.text)
                style = (p.style.name if p.style is not None else "") or ""
                m = re.match(r"Heading ([1-3])$", style)
                if p.text.strip() and (m or style == "Title"):
                    headings.append({"level": int(m.group(1)) if m else 1, "text": p.text.strip()})
            for t in d.tables:
                for r in t.rows:
                    parts.append(" | ".join(c.text for c in r.cells))
            text = "\n".join(parts)
        else:
            return Extracted("", [], _damaged(ext or ".file"))
    except Exception:  # noqa: BLE001 - a broken document gets an honest reason, the upload itself is kept
        return Extracted("", [], _damaged(ext))
    text = _tidy(text)
    if not text.strip():
        return Extracted("", [], EMPTY)
    return Extracted(text, headings, None)


def extract_text(filename: str, data: bytes) -> str:
    """Plain text of the document ('' when nothing could be extracted, e.g. a scanned PDF)."""
    return extract(filename, data).text


def safe_filename(filename: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", (filename or "file").split("/")[-1].split("\\")[-1]).strip() or "file"
    return name[:200]
