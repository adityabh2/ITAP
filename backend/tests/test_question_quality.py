"""Question quality (spec §8): stats, employee flags, quality score, detection lists and block/approve/archive."""
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core import clock
from app.models import QuestionFlag, QuestionOption, ReviewQueueItem, Skill
from app.modules.examinations.service import select_questions
from app.modules.question_allocation import service as allocation

from .conftest import ist


@pytest.fixture()
def taken(f, admin, db):
    """Five employees take a 3-question exam: everyone fails q_hard, everyone answers q_easy, nobody answers q_skip."""
    clock.set_now(ist(2026, 12, 7, 17, 0))
    emps = [f.user(f"qq{i}@test.local", f"Quality {i}") for i in range(5)]
    q_hard = f.question(admin, "Which port does the billing service use", ["8080", "9090"], [0], marks=2)
    q_easy = f.question(admin, "Is the sky blue on a clear day", ["True", "False"], [0], qtype="true_false")
    q_skip = f.question(admin, "Pick the refund window length", ["7 days", "30 days"], [1])
    a = f.assessment(admin, [q_hard["id"], q_easy["id"], q_skip["id"]], [e.id for e in emps])
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    attempts = {}
    for e in emps:
        st = f.api("POST", f"/exams/{inst['id']}/start", e, 200).json()
        hdr = {"X-Exam-Session": st["session_token"]}
        for q in st["questions"][:2]:
            f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", e, 200, headers=hdr,
                  json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][1 if q["position"] == 0 else 0]["id"]]})
        f.api("POST", f"/attempts/{st['attempt']['id']}/submit", e, 200, headers=hdr)
        attempts[e.id] = st
    return {"emps": emps, "hard": q_hard, "easy": q_easy, "skip": q_skip, "attempts": attempts, "instance": inst}


def _flag(f, emp, st, pos, expect=201, **kw):
    return f.api("POST", f"/my/results/{st['attempt']['id']}/flags", emp, expect,
                 json={"attempt_question_id": st["questions"][pos]["id"], "category": kw.get("category", "wrong_answer"),
                       "reason": kw.get("reason", "The answer key looks wrong to me")})


def test_question_stats_and_high_failure(f, admin, taken):
    hard = f.api("GET", f"/questions/{taken['hard']['id']}/quality", admin, 200).json()
    assert hard["times_used"] == 5 and hard["evaluated"] == 5
    assert hard["correct_pct"] == 0 and hard["incorrect_pct"] == 100 and hard["skipped_pct"] == 0
    assert hard["avg_time_seconds"] is None and hard["confidence"] == "normal"
    assert hard["quality_score"] == 60.0  # 100 - 40 x 100% failure
    skip = f.api("GET", f"/questions/{taken['skip']['id']}/quality", admin, 200).json()
    assert skip["skipped_pct"] == 100 and skip["quality_score"] == 45.0  # 100 - 40 - 15
    easy = f.api("GET", f"/questions/{taken['easy']['id']}/quality", admin, 200).json()
    assert easy["correct_pct"] == 100 and easy["quality_score"] == 100.0

    out = f.api("GET", "/questions/quality?failure_threshold=70&min_attempts=5", admin, 200).json()
    assert {r["id"] for r in out["high_failure"]} == {taken["hard"]["id"], taken["skip"]["id"]}
    # Minimum attempts is respected.
    out = f.api("GET", "/questions/quality?failure_threshold=70&min_attempts=6", admin, 200).json()
    assert out["high_failure"] == []
    f.api("GET", "/questions/quality", taken["emps"][0], 403)


def test_employee_flags_review_queue_and_frequently_flagged(f, admin, taken, db):
    e0, e1, e2 = taken["emps"][:3]
    st0, st1 = taken["attempts"][e0.id], taken["attempts"][e1.id]
    r = _flag(f, e0, st0, 0).json()
    assert r["status"] == "open" and r["review_item_id"]
    _flag(f, e0, st0, 0, expect=409)  # once per question per attempt
    _flag(f, e1, st1, 0, category="unclear", reason="Two answers could be right")
    _flag(f, e1, st1, 1, category="nonsense", expect=422)
    _flag(f, e2, st0, 0, expect=403)  # not their attempt
    items = f.api("GET", "/review-queue?item_type=question_flag", admin, 200).json()
    assert len(items) == 2 and all(i["question_id"] == taken["hard"]["id"] for i in items)
    res = f.api("GET", f"/my/results/{st0['attempt']['id']}", e0, 200).json()
    assert res["questions"][0]["flag"] == {"status": "open", "category": "wrong_answer"}
    assert res["questions"][1]["flag"] is None

    out = f.api("GET", "/questions/quality?flag_threshold=2", admin, 200).json()
    assert [r["id"] for r in out["frequently_flagged"]] == [taken["hard"]["id"]]
    assert out["frequently_flagged"][0]["open_flags"] == 2 and out["summary"]["open_flags"] == 2
    assert len(f.api("GET", f"/questions/flags?question_id={taken['hard']['id']}", admin, 200).json()) == 2

    # Blocking from the list resolves the flags and their review items, and the question can never be served again.
    out = f.api("POST", f"/questions/{taken['hard']['id']}/quality-action", admin, 200,
                json={"action": "block", "note": "Answer key wrong"}).json()
    assert out["status"] == "blocked" and out["flags_resolved"] == 2
    db.expire_all()
    assert {fl.status for fl in db.scalars(select(QuestionFlag))} == {"resolved"}
    assert {i.status for i in db.scalars(select(ReviewQueueItem).where(ReviewQueueItem.item_type == "question_flag"))} == {"resolved"}
    assert f.api("GET", "/questions/quality?flag_threshold=2", admin, 200).json()["frequently_flagged"] == []
    with pytest.raises(HTTPException):
        select_questions(db, {"question_ids": [taken["hard"]["id"]]})
    assert taken["hard"]["id"] not in {q.id for q in allocation._eligible(db, {"blueprint": [{"count": 1}]}, None)}

    # Approve brings it back; archive takes it out of circulation.
    assert f.api("POST", f"/questions/{taken['hard']['id']}/quality-action", admin, 200,
                 json={"action": "approve"}).json()["status"] == "active"
    assert f.api("POST", f"/questions/{taken['hard']['id']}/quality-action", admin, 200,
                 json={"action": "archive"}).json()["status"] == "archived"
    f.api("POST", f"/questions/{taken['hard']['id']}/quality-action", admin, 422, json={"action": "explode"})
    f.api("POST", f"/questions/{taken['hard']['id']}/quality-action", e0, 403, json={"action": "approve"})


def test_flag_requires_submitted_attempt(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    e = f.user("early@test.local")
    q = f.question(admin, "Some question text here", ["A", "B"], [0])
    a = f.assessment(admin, [q["id"]], [e.id])
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = f.api("POST", f"/exams/{inst['id']}/start", e, 200).json()
    _flag(f, e, st, 0, expect=409)


def test_invalid_options_and_duplicates(f, admin, db):
    skill = Skill(name="Ops")
    db.add(skill)
    db.commit()
    bad = f.question(admin, "Which tool deploys the platform", ["Helm", "Make", "Bash"], [0], skill_id=skill.id)
    db.execute(QuestionOption.__table__.update().where(QuestionOption.question_id == bad["id"]).values(is_correct=True))
    db.commit()
    a1 = f.question(admin, "What does the cache layer store for sessions", ["Tokens", "Logs"], [0], skill_id=skill.id)
    a2 = f.question(admin, "What does the cache layer store for sessions", ["Keys", "Files"], [0], skill_id=skill.id)
    out = f.api("GET", "/questions/quality", admin, 200).json()
    inv = {r["id"]: r for r in out["invalid_options"]}
    assert list(inv) == [bad["id"]] and inv[bad["id"]]["option_problems"] == ["Single-answer question with 3 correct options"]
    assert inv[bad["id"]]["quality_score"] == 70.0
    pairs = {(d["a"]["id"], d["b"]["id"]) for d in out["duplicates"]}
    assert (a1["id"], a2["id"]) in pairs
    dup = next(r for r in out["lowest_quality"] if r["id"] == a2["id"])
    assert dup["has_duplicate"] and dup["quality_score"] == 90.0
    f.api("POST", f"/questions/{bad['id']}/quality-action", admin, 409, json={"action": "approve"})
    assert f.api("POST", f"/questions/{bad['id']}/block", admin, 200).json()["status"] == "blocked"
    assert f.api("POST", f"/questions/{bad['id']}/unblock", admin, 200).json()["status"] == "active"



def test_rejected_question_cannot_be_revived(f, admin, db):
    """A rejected generated draft stays rejected: no archive/restore round trip and no edit."""
    from app.models import Question
    q = f.question(admin, "Which flag lists hidden files", ["ls -a", "ls -l"], [0])
    db.get(Question, q["id"]).status = "rejected"
    db.commit()
    for action in ("archive", "restore", "unblock", "block"):
        f.api("POST", f"/questions/{q['id']}/{action}", admin, 409)
    body = {"qtype": "single", "title": "Revived?", "options": [{"text": "a", "is_correct": True}, {"text": "b"}]}
    f.api("PUT", f"/questions/{q['id']}", admin, 409, json=body)
