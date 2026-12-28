"""Question quality (spec §8): per-question usage and outcome statistics, employee flags, a quality score and the
detection lists the bank's "Quality" view works from.

Quality score (0-100, higher is better), deliberately simple and explainable:
    100
    - 40 x failure rate      (share of servings not answered fully correctly; only with >= min_attempts servings)
    - 15 x skip rate         (same evidence rule)
    - 10 per open flag       (at most 30)
    - 30 if the answer options are invalid
    - 10 if the question has an exact or near duplicate
clamped to 0..100. `confidence` is "low" while the question has fewer than `min_attempts` servings.

Average answering time is not tracked per question (the engine stores answer saves, not viewing time), so
`avg_time_seconds` is always null.
"""
from collections import Counter, defaultdict

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import AttemptQuestion, Question, QuestionFlag, QuestionOption, ReviewQueueItem, User
from ...services.audit import audit
from ...utils import get_or_404, iso
from ...utils.pagination import PageParams, envelope, fetch
from .service import _norm, q_out, question_duplicates, question_stats, refill_modules

FAILURE_THRESHOLD = 70.0  # % of servings not answered fully correctly
MIN_ATTEMPTS = 5
FLAG_LIST_CAP = 500  # unpaged /questions/flags never returns more than this
FLAG_THRESHOLD = 2
LIST_STATUSES = ("active", "draft", "blocked")  # archived and superseded rows are out of circulation already
QUALITY_ACTIONS = {"approve": "active", "block": "blocked", "archive": "archived"}


def option_problems(qtype: str, options: list[tuple[str, bool]]) -> list[str]:
    """Structural problems with a question's answer options (independent of how employees answered)."""
    problems = []
    n_correct = sum(1 for _t, c in options if c)
    if len(options) < 2:
        problems.append("Fewer than two options")
    if qtype == "true_false" and len(options) != 2:
        problems.append("True/false question without exactly two options")
    if qtype == "multiple":
        if n_correct == 0:
            problems.append("No correct option")
        elif n_correct == len(options):
            problems.append("Every option is marked correct")
    elif n_correct != 1:
        problems.append(f"Single-answer question with {n_correct} correct options")
    if len({_norm(t) for t, _c in options}) != len(options):
        problems.append("Two options have the same text")
    return problems


def _options(db: Session, ids: list[int]) -> dict[int, list[tuple[str, bool]]]:
    out: dict[int, list[tuple[str, bool]]] = defaultdict(list)
    for qid, text, correct in db.execute(select(QuestionOption.question_id, QuestionOption.text, QuestionOption.is_correct)
                                         .where(QuestionOption.question_id.in_(ids or [-1]))
                                         .order_by(QuestionOption.question_id, QuestionOption.position)):
        out[qid].append((text, correct))
    return out


def _flag_counts(db: Session) -> tuple[Counter, Counter]:
    open_, total = Counter(), Counter()
    for qid, status, n in db.execute(select(QuestionFlag.question_id, QuestionFlag.status, func.count())
                                     .group_by(QuestionFlag.question_id, QuestionFlag.status)):
        total[qid] += n
        if status == "open":
            open_[qid] += n
    return open_, total


def _usage(db: Session) -> Counter:
    return Counter(dict(db.execute(select(AttemptQuestion.question_id, func.count())
                                   .group_by(AttemptQuestion.question_id)).all()))


def stats_for(s: dict | None, used: int, open_flags: int, total_flags: int, problems: list[str], duplicate: bool,
              min_attempts: int) -> dict:
    s = s or {"served": 0, "correct": 0, "wrong": 0, "partial": 0, "unanswered": 0}
    n = s["served"]

    def pct(k: str) -> float | None:
        return round(s[k] / n * 100, 1) if n else None
    out = {"times_used": used, "evaluated": n, "correct_pct": pct("correct"), "partial_pct": pct("partial"),
           "incorrect_pct": round((s["wrong"] + s["partial"]) / n * 100, 1) if n else None,
           "skipped_pct": pct("unanswered"),
           "failure_pct": round((n - s["correct"]) / n * 100, 1) if n else None,
           "avg_time_seconds": None, "open_flags": open_flags, "total_flags": total_flags,
           "option_problems": problems, "has_duplicate": duplicate,
           "confidence": "normal" if n >= min_attempts else "low"}
    score = 100.0
    if n >= min_attempts:
        score -= 40 * (n - s["correct"]) / n + 15 * s["unanswered"] / n
    score -= min(30, 10 * open_flags)
    score -= 30 if problems else 0
    score -= 10 if duplicate else 0
    out["quality_score"] = round(max(0.0, min(100.0, score)), 1)
    return out


def _summary(q: Question) -> dict:
    return {"id": q.id, "title": q.title, "qtype": q.qtype, "difficulty": q.difficulty, "status": q.status,
            "skill_id": q.skill_id, "category_id": q.category_id, "module_id": q.module_id, "version": q.version,
            "marks": q.marks, "source": q.source}


def quality_overview(db: Session, failure_threshold: float = FAILURE_THRESHOLD, min_attempts: int = MIN_ATTEMPTS,
                     flag_threshold: int = FLAG_THRESHOLD) -> dict:
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.status.in_(LIST_STATUSES)).order_by(Question.id))}
    stats = question_stats(db, set(qs))
    usage = _usage(db)
    open_flags, total_flags = _flag_counts(db)
    opts = _options(db, list(qs))
    dups = question_duplicates(db)
    dup_ids: set[int] = set()
    for g in dups["exact"]:
        dup_ids |= {g["kept"]["id"], *(c["id"] for c in g["copies"])}
    for pair in dups["similar"]:
        dup_ids |= {pair["a"]["id"], pair["b"]["id"]}
    rows = {}
    for qid, q in qs.items():
        problems = option_problems(q.qtype, opts.get(qid, []))
        rows[qid] = {**_summary(q), **stats_for(stats.get(qid), usage.get(qid, 0), open_flags.get(qid, 0),
                                                 total_flags.get(qid, 0), problems, qid in dup_ids, min_attempts)}
    high_failure = sorted((r for r in rows.values() if r["evaluated"] >= min_attempts
                           and r["failure_pct"] is not None and r["failure_pct"] >= failure_threshold),
                          key=lambda r: (-r["failure_pct"], r["id"]))
    flagged = sorted((r for r in rows.values() if r["open_flags"] >= flag_threshold),
                     key=lambda r: (-r["open_flags"], r["id"]))
    invalid = [r for r in rows.values() if r["option_problems"]]

    def with_rows(pair_side: dict) -> dict:
        return rows.get(pair_side["id"]) or pair_side
    duplicates = ([{"kind": "exact", "score": 1.0, "a": with_rows(g["kept"]), "b": with_rows(c)}
                   for g in dups["exact"] for c in g["copies"]]
                  + [{"kind": "similar", "score": p["score"], "a": with_rows(p["a"]), "b": with_rows(p["b"])}
                     for p in dups["similar"]])
    scored = [r["quality_score"] for r in rows.values()]
    return {
        "thresholds": {"failure_threshold": failure_threshold, "min_attempts": min_attempts,
                       "flag_threshold": flag_threshold},
        "summary": {"questions": len(rows), "average_quality": round(sum(scored) / len(scored), 1) if scored else None,
                    "high_failure": len(high_failure), "frequently_flagged": len(flagged), "invalid_options": len(invalid),
                    "duplicates": len(duplicates), "open_flags": sum(open_flags.values()),
                    "blocked": sum(1 for q in qs.values() if q.status == "blocked")},
        "high_failure": high_failure, "frequently_flagged": flagged, "invalid_options": invalid,
        "duplicates": duplicates[:200],
        "lowest_quality": sorted(rows.values(), key=lambda r: (r["quality_score"], r["id"]))[:50],
    }


def question_quality(db: Session, qid: int, min_attempts: int = MIN_ATTEMPTS) -> dict:
    q = get_or_404(db, Question, qid, "Question")
    stats = question_stats(db, {q.id}).get(q.id)
    used = db.scalar(select(func.count()).select_from(AttemptQuestion).where(AttemptQuestion.question_id == q.id)) or 0
    flags = list(db.scalars(select(QuestionFlag).where(QuestionFlag.question_id == q.id)
                            .order_by(QuestionFlag.created_at.desc(), QuestionFlag.id.desc())))
    problems = option_problems(q.qtype, _options(db, [q.id]).get(q.id, []))
    dups = question_duplicates(db)
    dup = any(q.id in {g["kept"]["id"], *(c["id"] for c in g["copies"])} for g in dups["exact"]) or \
        any(q.id in (p["a"]["id"], p["b"]["id"]) for p in dups["similar"])
    out = {**_summary(q), **stats_for(stats, used, sum(1 for f in flags if f.status == "open"), len(flags), problems,
                                      dup, min_attempts)}
    out["flags"] = flags_out(db, flags)
    return out


def flags_out(db: Session, flags: list[QuestionFlag]) -> list[dict]:
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({f.user_id for f in flags} | {-1})))}
    return [{"id": f.id, "question_id": f.question_id, "attempt_id": f.attempt_id, "category": f.category,
             "reason": f.reason, "status": f.status, "resolution": f.resolution, "employee": names.get(f.user_id),
             "user_id": f.user_id, "created_at": iso(f.created_at), "resolved_at": iso(f.resolved_at),
             "review_item_id": f.review_item_id} for f in flags]


def list_flags(db: Session, status: str = "open", question_id: int | None = None, category: str | None = None,
               search: str | None = None, page: int | None = None, page_size: int | None = None) -> list[dict] | dict:
    q = select(QuestionFlag)
    if status != "all":
        q = q.where(QuestionFlag.status.in_(status.split(",")))
    if question_id:
        q = q.where(QuestionFlag.question_id == question_id)
    if category:
        q = q.where(QuestionFlag.category.in_(category.split(",")))
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        q = q.where(or_(func.lower(QuestionFlag.reason).like(term),
                        QuestionFlag.question_id.in_(select(Question.id).where(func.lower(Question.title).like(term)))))
    p = PageParams(page, page_size, cap=FLAG_LIST_CAP)
    items, total = fetch(db, q.order_by(QuestionFlag.created_at.desc(), QuestionFlag.id.desc()), p)
    out = flags_out(db, items)
    return envelope(out, total, p) if p.paged else out


def resolve_flags(db: Session, cu: CurrentUser, q: Question, resolution: str) -> int:
    """Close the question's open flags and their review-queue items (adds to the caller's transaction)."""
    n = 0
    now = clock.now()
    for f in db.scalars(select(QuestionFlag).where(QuestionFlag.question_id == q.id, QuestionFlag.status == "open")):
        f.status, f.resolution, f.resolved_by, f.resolved_at = "resolved", resolution, cu.id, now
        if f.review_item_id:
            item = db.get(ReviewQueueItem, f.review_item_id)
            if item and item.status == "open":
                item.status = "resolved"
        n += 1
    return n


def quality_action(db: Session, cu: CurrentUser, qid: int, action: str, note: str | None = None) -> dict:
    """approve -> active (flags resolved, question stays), block -> blocked (never allocatable), archive -> archived."""
    if action not in QUALITY_ACTIONS:
        raise HTTPException(422, "Action must be approve, block or archive")
    q = get_or_404(db, Question, qid, "Question")
    if q.status == "superseded":
        raise HTTPException(409, "Act on the latest version of this question")
    if action == "approve" and option_problems(q.qtype, _options(db, [q.id]).get(q.id, [])):
        raise HTTPException(409, "Fix the answer options before approving this question")
    old = q.status
    q.status = QUALITY_ACTIONS[action]
    if action == "approve":
        q.reviewed_at = clock.now()
    resolved = resolve_flags(db, cu, q, {"approve": "approved", "block": "blocked", "archive": "archived"}[action])
    audit(db, cu.id, f"question.quality_{action}", "question", q.id, {"status": old},
          {"status": q.status, "note": note, "flags_resolved": resolved})
    db.commit()
    if old == "active" and q.status != "active" and q.module_id:
        refill_modules(db, {q.module_id}, cu.id)
    return {**q_out(db, q), "flags_resolved": resolved}
