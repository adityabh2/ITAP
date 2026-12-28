"""Bulk actions and CSV export for the Question Bank (design 2026-12-08).

A selection is either explicit ids or the list filter. A filter is re-run here and must still match the count the
user saw (`expected_total`), so nothing outside what was on screen is ever touched. "Delete" archives: questions are
never hard-deleted, and past exams keep their own snapshots. Every change is audited like the single-question action,
with `bulk: true`. Questions that do not qualify are skipped with a reason instead of failing the whole batch."""
import csv
import io

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import Question, QuestionFlag, QuestionOption, Skill, WorkModule
from ...services.audit import audit
from .quality import _options, option_problems, resolve_flags
from .service import question_query, refill_modules

MAX_BULK = 5000
# The audit name of each action: the same as for one question, so a history search finds both.
AUDIT_NAME = {"approve": "quality_approve", "activate": "restore", "deactivate": "block"}
ACTIONS = ("approve", "reject", "archive", "activate", "deactivate", "assign_module")
FILTER_KEYS = ("q", "qtype", "category_id", "skill_id", "difficulty", "status", "tag", "module_id", "source")


INT_KEYS = ("category_id", "skill_id", "module_id")


def _int(v, what: str) -> int:
    if isinstance(v, bool):
        raise HTTPException(422, f"{what} must be a number")
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().lstrip("-").isdigit():
        return int(v)
    raise HTTPException(422, f"{what} must be a number")


def clean_body(ids, flt, expected_total, module_id=None):
    """Validate the loosely-typed JSON body: wrong types are a 422, never a server error."""
    if ids is not None:
        if not isinstance(ids, list):
            raise HTTPException(422, "ids must be a list of numbers")
        ids = [_int(i, "Each id") for i in ids]
    if flt is not None:
        if not isinstance(flt, dict):
            raise HTTPException(422, "filter must be an object")
        unknown = set(flt) - set(FILTER_KEYS)
        if unknown:
            raise HTTPException(422, f"Unknown filter: {', '.join(sorted(unknown))}")
        out = {}
        for k, v in flt.items():
            if v is None or v == "":
                continue
            if k in INT_KEYS:
                out[k] = _int(v, k)
            elif isinstance(v, (str, int)) and not isinstance(v, bool):
                out[k] = str(v)
            else:
                raise HTTPException(422, f"{k} must be text")
        flt = out
    if expected_total is not None:
        expected_total = _int(expected_total, "expected_total")
    if module_id is not None:
        module_id = _int(module_id, "module_id")
    return ids, flt, expected_total, module_id


def _query(flt: dict):
    return question_query(**{k: flt.get(k) for k in FILTER_KEYS if k != "status"}, status=flt.get("status") or "active")


def _selected(db: Session, ids: list[int] | None, flt: dict | None,
              expected_total: int | None, exclude: list[int] | None = None) -> tuple[list[Question], list[dict]]:
    """The questions to act on, and picked ones skipped because they no longer match the list's filters.
    Picked ids may come with the filter they were picked under; they are then re-checked against it."""
    if ids is None and flt is None:
        raise HTTPException(422, "Send either ids or filter")
    if ids is not None:
        uniq = list(dict.fromkeys(ids))
        if len(uniq) > MAX_BULK:
            raise HTTPException(422, f"At most {MAX_BULK} questions at a time")
        found = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(uniq or [-1])))}
        qs = [found[i] for i in uniq if i in found]
        if flt is None:
            return qs, []
        still = set(db.scalars(_query(flt).with_only_columns(Question.id).where(Question.id.in_(uniq or [-1]))))
        return [q for q in qs if q.id in still], [{"id": q.id, "reason": "No longer matches the filters"}
                                                   for q in qs if q.id not in still]
    if expected_total is None:
        raise HTTPException(422, "expected_total is required with a filter")
    # One read: the rows acted on are exactly the rows counted.
    rows = list(db.scalars(_query(flt).order_by(Question.id).limit(MAX_BULK + 1)))
    if len(rows) > MAX_BULK:
        raise HTTPException(422, f"At most {MAX_BULK} questions at a time; narrow the filters")
    if len(rows) != expected_total:
        raise HTTPException(409, f"The matching questions changed ({len(rows)} now, {expected_total} selected). "
                                 "Refresh the list and select again.")
    left_out = set(exclude or ())
    return [q for q in rows if q.id not in left_out], []


def _exclude(ids) -> list[int]:
    """The rows unticked while "all matching" was selected."""
    if ids is None:
        return []
    if not isinstance(ids, list) or len(ids) > MAX_BULK:
        raise HTTPException(422, "exclude_ids must be a list of numbers")
    return [_int(i, "Each excluded id") for i in ids]


def _apply(db: Session, q: Question, action: str, module_id: int | None, opts: dict, flagged: set[int]) -> str | None:
    """Change one question; return a reason when it is skipped."""
    if q.status == "superseded":
        return "Older version; act on the latest one"
    if q.status == "rejected":
        return "Rejected questions cannot be changed"
    if action == "approve":
        if q.status == "active":
            return None if q.id in flagged else "Already active"  # approving a flagged question clears its flags
        if q.status not in ("draft", "blocked"):
            return f"Cannot approve a {q.status} question"
        if option_problems(q.qtype, opts.get(q.id, [])):
            return "Answer options need fixing first"
        q.status, q.reviewed_at = "active", clock.now()
    elif action == "reject":
        if q.status != "draft":
            return "Only drafts can be rejected"
        q.status = "rejected"
    elif action == "archive":
        if q.status == "archived":
            return "Already archived"
        q.status = "archived"
    elif action == "activate":
        if q.status == "active":
            return "Already active"
        if q.status not in ("archived", "blocked"):
            return f"Cannot activate a {q.status} question; approve drafts instead"
        q.status = "active"
    elif action == "deactivate":
        if q.status != "active":
            return "Only active questions can be deactivated"
        q.status = "blocked"
    elif action == "assign_module":
        if q.module_id == module_id:
            return "Already in this module"
        q.module_id = module_id
    return None


def bulk_action(db: Session, cu: CurrentUser, action: str, ids: list[int] | None, flt: dict | None,
                expected_total: int | None, module_id: int | None, exclude_ids=None) -> dict:
    if action not in ACTIONS:
        raise HTTPException(422, f"Action must be one of: {', '.join(ACTIONS)}")
    ids, flt, expected_total, module_id = clean_body(ids, flt, expected_total, module_id)
    if action == "assign_module" and module_id is not None and not db.get(WorkModule, module_id):
        raise HTTPException(404, "Module not found")
    qs, skipped = _selected(db, ids, flt, expected_total, _exclude(exclude_ids))
    total = len(qs) + len(skipped)
    opts = _options(db, [q.id for q in qs]) if action == "approve" else {}
    flagged = set(db.scalars(select(QuestionFlag.question_id).where(
        QuestionFlag.question_id.in_([q.id for q in qs] or [-1]), QuestionFlag.status == "open"))) \
        if action == "approve" else set()
    done, drained = 0, set()
    for q in qs:
        old = {"status": q.status, "module_id": q.module_id}
        reason = _apply(db, q, action, module_id, opts, flagged)
        if reason:
            skipped.append({"id": q.id, "reason": reason})
            continue
        new = {"status": q.status, "bulk": True}
        if action == "approve":
            new["flags_resolved"] = resolve_flags(db, cu, q, "approved")
        if action == "assign_module":
            new["module_id"] = q.module_id
        audit(db, cu.id, f"question.{AUDIT_NAME.get(action, action)}", "question", q.id, old, new)
        done += 1
        if old["module_id"] and old["status"] == "active" and (q.status != "active" or q.module_id != old["module_id"]):
            drained.add(old["module_id"])
    db.commit()
    refill_modules(db, drained, cu.id)
    return {"done": done, "skipped": skipped, "total": total}


def export_csv(db: Session, cu: CurrentUser, ids: list[int] | None, flt: dict | None, expected_total: int | None,
               exclude_ids=None) -> str:
    ids, flt, expected_total, _ = clean_body(ids, flt, expected_total)
    qs, _skipped = _selected(db, ids, flt, expected_total, _exclude(exclude_ids))
    qids = [q.id for q in qs]
    options: dict[int, list[QuestionOption]] = {}
    for o in db.scalars(select(QuestionOption).where(QuestionOption.question_id.in_(qids or [-1]))
                        .order_by(QuestionOption.question_id, QuestionOption.position)):
        options.setdefault(o.question_id, []).append(o)
    skills = dict(db.execute(select(Skill.id, Skill.name)).all()) if qs else {}
    mods = dict(db.execute(select(WorkModule.id, WorkModule.name).where(
        WorkModule.id.in_({q.module_id for q in qs if q.module_id} or {-1}))).all())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "question", "type", "difficulty", "marks", "skill", "module", "status", "options", "correct",
                "created"])

    def safe(v):  # a cell a spreadsheet would run as a formula gets a leading apostrophe
        s = "" if v is None else str(v)
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

    for q in qs:
        opts = options.get(q.id, [])
        w.writerow([q.id, safe(q.title), q.qtype, q.difficulty, q.marks, safe(skills.get(q.skill_id)),
                    safe(mods.get(q.module_id)), q.status, safe(" | ".join(o.text for o in opts)),
                    safe(" | ".join(o.text for o in opts if o.is_correct)),
                    q.created_at.date().isoformat() if q.created_at else ""])
    audit(db, cu.id, "question.export", "question", None, new={"count": len(qs), "answer_keys": True, "filter": flt, "ids": qids[:100]})
    db.commit()
    return "﻿" + buf.getvalue()
