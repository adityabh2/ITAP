"""Question bank: categories, versioned questions with duplicate detection, bulk create and CSV/XLSX import,
and question-quality analytics.

Transactions: endpoint functions commit; `create_question_row` only adds to the caller's transaction.
"""
import re

from fastapi import HTTPException
from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (QUESTION_TYPES, Attempt, AttemptQuestion, EvaluationResult, Question, QuestionCategory, QuestionFlag,
                       QuestionOption, ReviewQueueItem, Skill, WorkModule)
from ...services.audit import audit
from ...utils import get_or_404, iso, row, rows
from ...utils.pagination import MAX_PAGE_SIZE, PageParams, envelope, fetch
from ...utils.tables import parse_table
# One fingerprint shared with unique allocation and module exams (see question_allocation/identity.py).
from ..question_allocation.identity import (_norm, fingerprint, jaccard, near_identical,  # noqa: F401 - re-exported
                                            option_words, stem_words)
from .duplicates import BankIndex, Match, lock_writes, refuse_duplicate
from .schemas import OptionIn, QCatIn, QuestionIn


# ---------------------------------------------------------------- categories

def list_categories(db: Session) -> list[dict]:
    return rows(db.scalars(select(QuestionCategory).order_by(QuestionCategory.name)))


def create_category(db: Session, cu: CurrentUser, body: QCatIn) -> dict:
    if db.scalar(select(QuestionCategory.id).where(func.lower(QuestionCategory.name) == body.name.lower(),
                                                   QuestionCategory.parent_id.is_(body.parent_id) if body.parent_id is None
                                                   else QuestionCategory.parent_id == body.parent_id)):
        raise HTTPException(409, "Category already exists")
    c = QuestionCategory(**body.model_dump())
    db.add(c)
    db.flush()
    audit(db, cu.id, "question_category.create", "question_category", c.id, new=body.model_dump())
    db.commit()
    return row(c)


def update_category(db: Session, cu: CurrentUser, cid: int, body: QCatIn) -> dict:
    c = get_or_404(db, QuestionCategory, cid, "Category")
    if body.parent_id == cid:
        raise HTTPException(422, "A category cannot be its own parent")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    audit(db, cu.id, "question_category.update", "question_category", c.id, new=body.model_dump())
    db.commit()
    return row(c)


# ---------------------------------------------------------------- identity & validation



def validate_question(db: Session, q: QuestionIn) -> None:
    if q.qtype not in QUESTION_TYPES:
        raise HTTPException(422, f"Question type must be one of {', '.join(QUESTION_TYPES)}")
    if q.difficulty not in ("easy", "medium", "hard"):
        raise HTTPException(422, "Difficulty must be easy, medium or hard")
    n_correct = sum(1 for o in q.options if o.is_correct)
    if q.qtype == "true_false":
        if len(q.options) != 2:
            raise HTTPException(422, "True/False questions need exactly two options")
    elif len(q.options) < 2:
        raise HTTPException(422, "Provide at least two options")
    if len(q.options) > 10:
        raise HTTPException(422, "At most ten options")
    if len({_norm(o.text) for o in q.options}) != len(q.options):
        raise HTTPException(422, "Options must be distinct")
    if q.qtype == "multiple":
        if n_correct < 1:
            raise HTTPException(422, "Mark at least one correct option")
    elif n_correct != 1:
        raise HTTPException(422, "Mark exactly one correct option")
    if q.qtype in ("scenario", "situation") and not (q.scenario or "").strip():
        raise HTTPException(422, "Scenario/situation questions need scenario text")
    if q.negative_marks > q.marks:
        raise HTTPException(422, "Negative marks cannot exceed marks")
    if q.skill_id and not db.get(Skill, q.skill_id):
        raise HTTPException(422, "Unknown skill")
    if q.image_url and not q.image_url.startswith(("http://", "https://", "/")):
        raise HTTPException(422, "Image must be a URL")


def q_out(db: Session, q: Question, with_options: bool = True) -> dict:
    out = row(q)
    if with_options:
        out["options"] = [{"id": o.id, "text": o.text, "is_correct": o.is_correct, "position": o.position}
                          for o in db.scalars(select(QuestionOption).where(QuestionOption.question_id == q.id)
                                              .order_by(QuestionOption.position))]
    out["usage_count"] = db.scalar(select(func.count()).select_from(AttemptQuestion).where(
        AttemptQuestion.question_id == q.id))
    return out


def q_list(db: Session, qs: list[Question]) -> list[dict]:
    """`q_out` for one page of the bank, with one query each for the options, the use counts and the module names."""
    ids = [q.id for q in qs] or [-1]
    options: dict[int, list[dict]] = {}
    for o in db.scalars(select(QuestionOption).where(QuestionOption.question_id.in_(ids))
                        .order_by(QuestionOption.question_id, QuestionOption.position)):
        options.setdefault(o.question_id, []).append(
            {"id": o.id, "text": o.text, "is_correct": o.is_correct, "position": o.position})
    used = dict(db.execute(select(AttemptQuestion.question_id, func.count()).where(
        AttemptQuestion.question_id.in_(ids)).group_by(AttemptQuestion.question_id)).all())
    last = dict(db.execute(select(AttemptQuestion.question_id, func.max(Attempt.started_at)).join(Attempt, Attempt.id == AttemptQuestion.attempt_id)
                           .where(AttemptQuestion.question_id.in_(ids)).group_by(AttemptQuestion.question_id)).all())
    names = dict(db.execute(select(WorkModule.id, WorkModule.name).where(
        WorkModule.id.in_({q.module_id for q in qs if q.module_id} or {-1}))).all())
    return [{**row(q), "options": options.get(q.id, []), "usage_count": used.get(q.id, 0), "last_used_at": iso(last.get(q.id)),
             "module_name": names.get(q.module_id)} for q in qs]


def create_question_row(db: Session, cu: CurrentUser, body: QuestionIn, root_id: int | None = None, version: int = 1,
                        source: str = "manual", module_id: int | None = None) -> Question:
    fp = fingerprint(body.title, [o.text for o in body.options])
    if not body.allow_duplicate:
        dup = db.scalar(select(Question.id).where(Question.fingerprint == fp, Question.status == "active",
                                                  or_(Question.root_id.is_(None), Question.root_id != (root_id or -1))))
        if dup:
            raise HTTPException(409, f"Duplicate of active question #{dup}")
    q = Question(**body.model_dump(exclude={"options", "allow_duplicate"}), fingerprint=fp, created_by=cu.id,
                 root_id=root_id, version=version, source=source, module_id=module_id, reviewed_at=clock.now() if source == "manual" else None)
    db.add(q)
    db.flush()
    if root_id is None:
        q.root_id = q.id
    for i, o in enumerate(body.options):
        db.add(QuestionOption(question_id=q.id, position=i, text=o.text.strip(), is_correct=o.is_correct))
    return q


# ---------------------------------------------------------------- questions

def question_query(q: str | None = None, qtype: str | None = None, category_id: int | None = None,
                   skill_id: int | None = None, difficulty: str | None = None, status: str = "active",
                   tag: str | None = None, module_id: int | None = None, source: str | None = None):
    """The Question Bank filter as one SELECT (no ordering): shared by the list, bulk actions and export, so a
    selection "all matching" always means exactly what the list shows."""
    stmt = select(Question)
    if status != "all":
        stmt = stmt.where(Question.status.in_(status.split(",")))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Question.title).like(like), func.lower(Question.scenario).like(like)))
    if qtype:
        stmt = stmt.where(Question.qtype.in_(qtype.split(",")))
    if category_id:
        stmt = stmt.where(or_(Question.category_id == category_id, Question.subcategory_id == category_id))
    if skill_id:
        stmt = stmt.where(Question.skill_id == skill_id)
    if module_id:
        stmt = stmt.where(Question.module_id == module_id)
    if source:
        stmt = stmt.where(Question.source.in_(source.split(",")))
    if difficulty:
        stmt = stmt.where(Question.difficulty.in_(difficulty.split(",")))
    if tag:
        # Tags are a JSON list; match the quoted element in its text form (portable across SQLite and PostgreSQL).
        stmt = stmt.where(cast(Question.tags, String).like(f'%"{tag.replace("%", "").replace('"', "")}"%'))
    return stmt


def list_questions(db: Session, q: str | None, qtype: str | None, category_id: int | None, skill_id: int | None,
                   difficulty: str | None, status: str, tag: str | None, page: int, page_size: int,
                   module_id: int | None = None, source: str | None = None, sort: str | None = None,
                   cu: CurrentUser | None = None) -> dict:
    """Always paged in the database (page defaults to 1). `sort`: id (default newest first) | title | difficulty |
    marks | updated | status | module | skill, `-` prefix for descending; difficulty and status follow their natural
    order, not the alphabet. Items carry answer keys, so with `cu` the read is audited once per
    request (question.list, with the filter summary)."""
    stmt = question_query(q, qtype, category_id, skill_id, difficulty, status, tag, module_id, source)
    key, desc = (sort or "-id").lstrip("-"), (sort or "-id").startswith("-")
    sorts = {"id": Question.id, "title": Question.title, "marks": Question.marks,
             "updated": Question.updated_at, "created": Question.created_at,
             "difficulty": case({"easy": 1, "medium": 2, "hard": 3}, value=Question.difficulty, else_=4),
             "status": case({"draft": 1, "active": 2, "blocked": 3, "archived": 4}, value=Question.status, else_=5),
             # "" keeps questions without a module or skill together on every database.
             "module": func.coalesce(select(func.lower(WorkModule.name)).where(
                 WorkModule.id == Question.module_id).scalar_subquery(), ""),
             "skill": func.coalesce(select(func.lower(Skill.name)).where(
                 Skill.id == Question.skill_id).scalar_subquery(), "")}
    col = sorts.get(key)
    if col is None:
        col, desc = Question.id, True
    p = PageParams(page, page_size, cap=MAX_PAGE_SIZE)
    items, total = fetch(db, stmt.order_by(col.desc() if desc else col.asc(),
                                           Question.id.desc() if desc else Question.id.asc()), p)
    out = envelope(q_list(db, items), total or 0, p)
    if cu is not None:
        filters = {k: v for k, v in {"q": q, "qtype": qtype, "category_id": category_id, "skill_id": skill_id,
                                     "difficulty": difficulty, "status": status, "tag": tag, "module_id": module_id,
                                     "source": source, "sort": sort}.items() if v not in (None, "")}
        audit(db, cu.id, "question.list", "question", None,
              new={"filters": filters, "page": p.page, "page_size": p.page_size, "returned": len(items),
                   "total": total or 0, "answer_keys": True})
        db.commit()
    return out


def question_duplicates(db: Session) -> dict:
    from ..question_allocation.service import normalise, q_hash
    groups: dict[str, list[Question]] = {}
    for x in db.scalars(select(Question).where(Question.status == "active").order_by(Question.id)):
        groups.setdefault(q_hash(x), []).append(x)
    exact = [{"kept": {"id": g[0].id, "text": g[0].title}, "copies": [{"id": c.id, "text": c.title} for c in g[1:]]}
             for g in groups.values() if len(g) > 1]
    by_skill: dict[int | None, list[tuple[frozenset, str, Question]]] = {}
    for x in db.scalars(select(Question).where(Question.status != "superseded").order_by(Question.id)):
        words = frozenset(normalise(f"{x.title} {x.scenario or ''}").split())
        if words:
            by_skill.setdefault(x.skill_id, []).append((words, q_hash(x), x))
    similar: list[dict] = []
    for items in by_skill.values():
        items.sort(key=lambda t: (len(t[0]), t[2].id))
        for i, (wa, ha, qa) in enumerate(items):
            for wb, hb, qb in items[i + 1:]:
                if len(wa) < 0.85 * len(wb):
                    break  # sizes only grow from here and Jaccard <= |a| / |b|
                if ha == hb:
                    continue  # identical normalised text: an exact duplicate
                score = len(wa & wb) / len(wa | wb)
                if score >= 0.85:
                    a, b = sorted((qa, qb), key=lambda q: q.id)
                    similar.append({"a": {"id": a.id, "text": a.title, "status": a.status},
                                    "b": {"id": b.id, "text": b.title, "status": b.status}, "score": round(score, 3)})
    similar.sort(key=lambda p: (-p["score"], p["a"]["id"], p["b"]["id"]))
    return {"exact": exact, "similar": similar[:200]}


def get_question(db: Session, qid: int, cu: CurrentUser | None = None) -> dict:
    """One question with its answer key; the read is audited (question.view)."""
    out = q_out(db, get_or_404(db, Question, qid, "Question"))
    if cu is not None:
        audit(db, cu.id, "question.view", "question", qid, new={"answer_key": True, "status": out.get("status")})
        db.commit()
    return out


def _texts(body: QuestionIn) -> list[str]:
    return [o.text for o in body.options]


def create_question(db: Session, cu: CurrentUser, body: QuestionIn) -> dict:
    validate_question(db, body)
    match = refuse_duplicate(db, body.title, body.scenario, _texts(body), body.allow_duplicate)
    q = create_question_row(db, cu, body)
    audit(db, cu.id, "question.create", "question", q.id, new=body.model_dump())
    _audit_override(db, cu, q.id, match)
    db.commit()
    return q_out(db, q)


def _audit_override(db: Session, cu: CurrentUser, qid: int, match: Match | None) -> None:
    if match:
        audit(db, cu.id, "question.duplicate_override", "question", qid,
              new={"similar_to": match.id, "similarity": round(match.score, 3)})


def update_question(db: Session, cu: CurrentUser, qid: int, body: QuestionIn) -> dict:
    q = get_or_404(db, Question, qid, "Question")
    if q.status == "superseded":
        raise HTTPException(409, "Edit the latest version of this question")
    if q.status == "rejected":
        raise HTTPException(409, "This generated question was rejected; write a new question instead")
    validate_question(db, body)
    match = refuse_duplicate(db, body.title, body.scenario, _texts(body), body.allow_duplicate, family=q.root_id or q.id)
    _audit_override(db, cu, q.id, match)
    used = db.scalar(select(AttemptQuestion.id).where(AttemptQuestion.question_id == q.id).limit(1))
    old = q_out(db, q)
    if used:
        q.status = "superseded"
        db.flush()
        # A revision stays linked to its module and keeps its origin (the text may now be partly manual).
        new_q = create_question_row(db, cu, body, root_id=q.root_id or q.id, version=q.version + 1, source=q.source,
                                    module_id=q.module_id)
        audit(db, cu.id, "question.revise", "question", new_q.id, {"from_question": q.id, "version": q.version},
              {"version": new_q.version, **body.model_dump()})
        db.commit()
        return q_out(db, new_q)
    fp = fingerprint(body.title, _texts(body))
    for k, v in body.model_dump(exclude={"options", "allow_duplicate"}).items():
        setattr(q, k, v)
    q.fingerprint, q.reviewed_at = fp, clock.now()
    db.query(QuestionOption).filter(QuestionOption.question_id == q.id).delete()
    for i, o in enumerate(body.options):
        db.add(QuestionOption(question_id=q.id, position=i, text=o.text.strip(), is_correct=o.is_correct))
    audit(db, cu.id, "question.update", "question", q.id, {"title": old["title"], "options": old["options"]},
          {"title": body.title, "options": [o.model_dump() for o in body.options]})
    db.commit()
    return q_out(db, q)


def question_action(db: Session, cu: CurrentUser, qid: int, action: str) -> dict:
    q = get_or_404(db, Question, qid, "Question")
    # A rejected AI/template draft is final: archiving and restoring must not bring it back into the bank.
    if q.status == "rejected":
        raise HTTPException(409, "This generated question was rejected and cannot be changed")
    if action == "archive":
        q.status = "archived"
    elif action == "block":
        if q.status == "superseded":
            raise HTTPException(409, "Block the latest version of this question")
        q.status = "blocked"  # never served or allocated (pools only draw "active" questions)
    elif action in ("restore", "unblock"):
        if q.status not in ("archived", "blocked"):
            raise HTTPException(409, "Only archived or blocked questions can be restored")
        q.status, q.reviewed_at = "active", clock.now()
    elif action == "reviewed":
        if q.status != "active":
            raise HTTPException(409, "Only questions in use can be confirmed. Approve this one first")
        q.reviewed_at = clock.now()
    else:
        raise HTTPException(404, "Unknown action")
    audit(db, cu.id, f"question.{action}", "question", q.id, new={"status": q.status})
    db.commit()
    if q.status != "active" and q.module_id:
        refill_modules(db, {q.module_id}, cu.id)
    return q_out(db, q)


def refill_modules(db: Session, module_ids: set[int], actor_id: int | None) -> None:
    """After questions left a module's pool: draft or ask for replacements now, not only days before the next exam."""
    from ..module_exams.service import on_module_changed  # local: module_exams imports this package
    for mid in sorted(module_ids):
        on_module_changed(db, mid, actor_id)


def question_history(db: Session, qid: int, cu: CurrentUser | None = None) -> list[dict]:
    q = get_or_404(db, Question, qid, "Question")
    versions = db.scalars(select(Question).where(Question.root_id == (q.root_id or q.id)).order_by(Question.version))
    out = [q_out(db, v) for v in versions]
    if cu is not None:
        audit(db, cu.id, "question.view", "question", qid,
              new={"answer_key": True, "history": True, "versions": [v["id"] for v in out]})
        db.commit()
    return out


def bulk_create(db: Session, cu: CurrentUser, body: list[QuestionIn]) -> dict:
    errors = []
    lock_writes(db)
    bank = BankIndex(db)
    for i, q in enumerate(body):
        try:
            validate_question(db, q)
        except HTTPException as e:
            errors.append({"index": i, "error": e.detail})
            continue
        match = None if q.allow_duplicate else bank.find(q.title, q.scenario, _texts(q))
        if match:
            errors.append({"index": i, "error": match.message()})
        else:
            bank.remember(q.title, q.scenario, _texts(q))
    if errors:
        raise HTTPException(422, {"errors": errors})
    created = []
    for q in body:
        created.append(create_question_row(db, cu, q).id)
    audit(db, cu.id, "question.bulk_create", "question", None, new={"ids": created})
    db.commit()
    return {"created": created}


def _row_to_question(db: Session, r: dict, cats: dict, skills: dict) -> QuestionIn:
    opts = [o.strip() for o in (r.get("options") or "").split("|") if o.strip()]
    qtype = (r.get("type") or "single").strip().lower()
    if qtype == "true_false" and not opts:
        opts = ["True", "False"]
    correct_raw = [c.strip().upper() for c in re.split(r"[;,]", r.get("correct") or "") if c.strip()]
    correct: set[int] = set()
    for c in correct_raw:
        if c.isdigit():
            correct.add(int(c) - 1)
        elif len(c) == 1 and c.isalpha():
            correct.add(ord(c) - 65)
        elif c in ("TRUE", "FALSE") and qtype == "true_false":
            correct.add(0 if c == "TRUE" else 1)
        else:
            raise HTTPException(422, f"Unrecognised correct answer '{c}'")
    if any(i >= len(opts) or i < 0 for i in correct):
        raise HTTPException(422, "Correct answer refers to a missing option")
    cat = (r.get("category") or "").strip().lower()
    sub = (r.get("subcategory") or "").strip().lower()
    sk = (r.get("skill") or "").strip().lower()
    if cat and cat not in cats:
        raise HTTPException(422, f"Unknown category '{r.get('category')}'")
    if sub and sub not in cats:
        raise HTTPException(422, f"Unknown subcategory '{r.get('subcategory')}'")
    if sk and sk not in skills:
        raise HTTPException(422, f"Unknown skill '{r.get('skill')}'")
    return QuestionIn(
        qtype=qtype, title=(r.get("title") or "").strip(), description=r.get("description") or None,
        scenario=r.get("scenario") or None, category_id=cats.get(cat), subcategory_id=cats.get(sub),
        skill_id=skills.get(sk), difficulty=(r.get("difficulty") or "medium").strip().lower(),
        marks=float(r.get("marks") or 1), negative_marks=float(r.get("negative_marks") or 0),
        explanation=r.get("explanation") or None,
        tags=[t.strip() for t in (r.get("tags") or "").split(";") if t.strip()],
        options=[OptionIn(text=o, is_correct=i in correct) for i, o in enumerate(opts)])


def import_questions(db: Session, cu: CurrentUser, filename: str, raw: bytes, dry_run: bool) -> dict:
    records = parse_table(filename, raw)
    cats = {c.name.lower(): c.id for c in db.scalars(select(QuestionCategory))}
    skills = {s.name.lower(): s.id for s in db.scalars(select(Skill))}
    results = []
    lock_writes(db)
    bank = BankIndex(db)
    for i, r in enumerate(records, start=2):
        try:
            qin = _row_to_question(db, r, cats, skills)
            validate_question(db, qin)
            match = bank.find(qin.title, qin.scenario, _texts(qin))
            if match:
                raise HTTPException(422, match.message().replace("in this list", "in this file").replace(", or allow the duplicate", ""))
            bank.remember(qin.title, qin.scenario, _texts(qin))
            if not dry_run:
                create_question_row(db, cu, qin, source="import")
            results.append({"row": i, "title": qin.title, "errors": []})
        except HTTPException as e:
            results.append({"row": i, "title": r.get("title"), "errors": [e.detail]})
        except (ValueError, TypeError) as e:
            results.append({"row": i, "title": r.get("title"), "errors": [str(e)]})
    if not dry_run:
        if any(x["errors"] for x in results):
            db.rollback()
            raise HTTPException(422, {"message": "Fix the errors and import again; nothing was imported.", "rows": results})
        audit(db, cu.id, "question.import", "question", None, new={"rows": len(results)})
        db.commit()
    return {"dry_run": dry_run, "rows": results, "valid": sum(1 for x in results if not x["errors"]),
            "invalid": sum(1 for x in results if x["errors"])}


# ---------------------------------------------------------------- analytics

def question_stats(db: Session, question_ids: set[int] | None = None) -> dict[int, dict]:
    stats: dict[int, dict] = {}
    for (pq,) in db.execute(select(EvaluationResult.per_question)):
        for item in pq or []:
            qid = item["question_id"]
            if question_ids is not None and qid not in question_ids:
                continue
            s = stats.setdefault(qid, {"served": 0, "correct": 0, "wrong": 0, "partial": 0, "unanswered": 0})
            s["served"] += 1
            s[item["outcome"]] += 1
    for s in stats.values():
        n = s["served"] or 1
        s["success_rate"] = round(s["correct"] / n * 100, 1)
        s["skip_rate"] = round(s["unanswered"] / n * 100, 1)
        s["wrong_rate"] = round((s["wrong"] + s["partial"]) / n * 100, 1)
    return stats


def question_analytics(db: Session, min_served: int = 3) -> dict:
    stats = question_stats(db)
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(list(stats))))} if stats else {}
    disputes = {qid: n for qid, n in db.execute(select(ReviewQueueItem.question_id, func.count()).where(
        ReviewQueueItem.item_type == "question_dispute").group_by(ReviewQueueItem.question_id))}
    employee_flags = {qid: n for qid, n in db.execute(select(QuestionFlag.question_id, func.count()).where(
        QuestionFlag.status == "open").group_by(QuestionFlag.question_id))}
    out = []
    for qid, s in stats.items():
        q = qs.get(qid)
        if not q:
            continue
        flags = []
        if s["served"] >= min_served:
            if s["success_rate"] < 25:
                flags.append("Very low success rate — check the answer key or wording")
            if s["skip_rate"] > 30:
                flags.append("Frequently skipped — possibly unclear")
            if q.difficulty == "easy" and s["success_rate"] < 50:
                flags.append("Marked easy but performs like a hard question")
            if q.difficulty == "hard" and s["success_rate"] > 90:
                flags.append("Marked hard but almost everyone answers correctly")
        if disputes.get(qid):
            flags.append(f"{disputes[qid]} dispute(s) raised")
        if employee_flags.get(qid):
            flags.append(f"{employee_flags[qid]} open employee flag(s)")
        out.append({"question_id": qid, "title": q.title, "difficulty": q.difficulty, "qtype": q.qtype,
                    "skill_id": q.skill_id, "status": q.status, "version": q.version, **s, "flags": flags})
    out.sort(key=lambda x: (-len(x["flags"]), x["success_rate"]))
    by_diff: dict[str, dict] = {}
    for x in out:
        d = by_diff.setdefault(x["difficulty"], {"served": 0, "correct": 0})
        d["served"] += x["served"]
        d["correct"] += x["correct"]
    return {"questions": out, "by_difficulty": {k: round(v["correct"] / v["served"] * 100, 1) if v["served"] else None
                                                for k, v in by_diff.items()}}
