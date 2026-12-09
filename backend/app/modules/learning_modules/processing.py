"""Reading uploaded learning files in the worker: text, headings and sections, with an honest status per file
(queued → processing → ready | failed with the reason). A file with no readable text is never "ready"."""
import logging
import re
import time
from datetime import timedelta

from sqlalchemy import String, cast, or_, select, update
from sqlalchemy.orm import Session

from ...core import clock
from ...integrations.storage import evidence as storage
from ...models import LearningMaterial, WorkModule
from .materials import MAX_EXTRACTED_CHARS, extract

log = logging.getLogger(__name__)

NO_TEXT = "No text was extracted from this file"
GENERAL = "General"
BATCH = 5  # at most this many files per worker tick ...
TICK_BUDGET_S = 5.0  # ... and none started after this long: the same loop expires and evaluates exams
STUCK_AFTER = timedelta(minutes=10)  # a file "processing" longer than this was dropped by a crashed worker


def backfill_material_status(db: Session) -> int:
    """Materials created before processing existed (migration 0015): links and files with text are ready, files
    without text failed. Returns the number of rows updated."""
    n = 0
    for stmt in (
        update(LearningMaterial).where(LearningMaterial.status.is_(None), LearningMaterial.kind == "url")
        .values(status="ready"),
        update(LearningMaterial).where(LearningMaterial.status.is_(None), LearningMaterial.text_chars > 0)
        .values(status="ready"),
        update(LearningMaterial).where(LearningMaterial.status.is_(None)).values(status="failed", error=NO_TEXT),
    ):
        n += db.execute(stmt).rowcount or 0
    db.commit()
    return n


def _norm(s: str) -> str:
    """Lowercase, numbering ("1.", "2.3", "A)") and punctuation stripped, spaces collapsed."""
    s = re.sub(r"^\s*(?:\d+(?:\.\d+)*|[A-Za-z])[.)]\s+|^\s*\d+(?:\.\d+)*\s+", "", s.strip())
    return " ".join(re.sub(r"[^\w\s]", " ", s.casefold()).split())


def split_sections(text: str, headings: list[dict], topics: list[str]) -> list[dict]:
    """Cut the text at each heading found in order. A section's topic is the module topic its heading names; a
    sub-heading that names none stays under the topic of the heading above it; anything else is "General"."""
    by_name = {_norm(t): t for t in topics if _norm(t)}
    cuts: list[tuple[int, dict]] = []
    pos, low = 0, text.casefold()
    for h in headings:
        i = low.find(h["text"].casefold().strip(), pos)
        if i < 0:
            continue
        cuts.append((i, h))
        pos = i + len(h["text"])
    sections: list[dict] = []
    if not cuts:
        return [{"index": 0, "heading": None, "topic": GENERAL, "start": 0, "end": len(text)}] if text else []
    if text[:cuts[0][0]].strip():
        sections.append({"index": 0, "heading": None, "topic": GENERAL, "start": 0, "end": cuts[0][0]})
    stack: list[tuple[int, str]] = []  # (level, topic) of the enclosing headings
    for n, (start, h) in enumerate(cuts):
        end = cuts[n + 1][0] if n + 1 < len(cuts) else len(text)
        level = int(h.get("level") or 1)
        while stack and stack[-1][0] >= level:
            stack.pop()
        topic = by_name.get(_norm(h["text"])) or (stack[-1][1] if stack else GENERAL)
        stack.append((level, topic))
        sections.append({"index": len(sections), "heading": h["text"], "topic": topic, "start": start, "end": end})
    return sections


def process_material(db: Session, material: LearningMaterial) -> None:
    """Read one stored file and record ready (text, headings, sections) or failed (reason). Commits. If the file was
    replaced while it was being read, the result is dropped: the replacement is queued and read next."""
    module = db.get(WorkModule, material.module_id)
    key = material.storage_key
    try:
        out = extract(material.filename or "", storage.get(key))
    except Exception:  # noqa: BLE001 - storage/decryption trouble is a failure of this file, not of the worker
        log.exception("reading material %s failed", material.id)
        out = None
    now = clock.now()
    if out is None or out.error:
        material.status, material.error = "failed", (out.error if out else "The stored file could not be read")
        material.extracted_text, material.text_chars, material.headings, material.sections = None, 0, None, None
    else:
        text = out.text[:MAX_EXTRACTED_CHARS]
        material.status, material.error = "ready", None
        material.extracted_text, material.text_chars, material.headings = text, len(text), out.headings
        material.sections = split_sections(text, out.headings, list(module.topics or []) if module else [])
    material.processed_at = now
    if db.scalar(select(LearningMaterial.storage_key).where(LearningMaterial.id == material.id)) != key:
        db.rollback()
        return
    db.commit()


def resplit_module(db: Session, module: WorkModule) -> None:
    """Re-map every ready file's sections after the module's topics change. Commits."""
    topics = list(module.topics or [])
    for m in db.scalars(select(LearningMaterial).where(LearningMaterial.module_id == module.id,
                                                      LearningMaterial.status == "ready",
                                                      LearningMaterial.kind == "file")):
        m.sections = split_sections(m.extracted_text or "", m.headings or [], topics)
    db.commit()


def process_queue(db: Session) -> int:
    """Worker job: read waiting files one at a time (and re-take ones stuck in processing), up to BATCH or until
    TICK_BUDGET_S has passed. One file that breaks unexpectedly is marked failed; the others still run."""
    deadline, n = time.monotonic() + TICK_BUDGET_S, 0
    while n < BATCH and time.monotonic() < deadline:
        stale = clock.now() - STUCK_AFTER
        m = db.scalar(select(LearningMaterial).where(
            LearningMaterial.kind == "file",
            or_(LearningMaterial.status == "queued",
                (LearningMaterial.status == "processing") & (LearningMaterial.processing_started_at < stale)))
            .order_by(LearningMaterial.id).limit(1))
        if m is None:
            break
        m.status, m.processing_started_at = "processing", clock.now()
        db.commit()
        n += 1
        try:
            process_material(db, m)
        except Exception:  # noqa: BLE001 - one bad file never stops the others
            log.exception("processing material %s failed", m.id)
            db.rollback()
            db.execute(update(LearningMaterial).where(LearningMaterial.id == m.id).values(
                status="failed", error="This file could not be read", processed_at=clock.now()))
            db.commit()
    return n + upgrade_legacy(db)


def upgrade_legacy(db: Session, limit: int = 20) -> int:
    """Files marked ready by migration 0015 have their text but no sections (and no headings). Split their stored text
    so they can be read in the app; headings come back if someone presses Retry. Returns how many were upgraded."""
    rows = list(db.scalars(select(LearningMaterial).where(
        LearningMaterial.kind == "file", LearningMaterial.status == "ready",
        or_(LearningMaterial.sections.is_(None), cast(LearningMaterial.sections, String) == "null"),
        LearningMaterial.text_chars > 0).order_by(LearningMaterial.id).limit(limit)))
    for m in rows:
        module = db.get(WorkModule, m.module_id)
        m.sections = split_sections(m.extracted_text or "", m.headings or [], list(module.topics or []) if module else [])
    if rows:
        db.commit()
    return len(rows)
