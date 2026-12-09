"""Acceptance tests for the examination timer, autosave, automatic submission and scoring (spec §12, §28)."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import Attempt, EvaluationResult
from app.modules.evaluation import service as evaluation
from app.modules.evaluation.service import score_question
from app.modules.examinations import service as exam
from app.services import scheduler

from .conftest import ist


@pytest.fixture()
def setup(f, admin):
    emp = f.user("emp@test.local", "Employee One")
    q1 = f.question(admin, "Q1 capital", ["A", "B", "C"], [0], marks=2, negative=0.5)
    q2 = f.question(admin, "Q2 multi", ["W", "X", "Y", "Z"], [0, 1], qtype="multiple", marks=2, negative=0.5)
    q3 = f.question(admin, "Q3 tf", ["True", "False"], [1], qtype="true_false", marks=1)
    return {"emp": emp, "qids": [q1["id"], q2["id"], q3["id"]]}


def _schedule(f, admin, setup, window=60, opens="2026-12-07T18:00", **settings):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    a = f.assessment(admin, setup["qids"], [setup["emp"].id], **settings)
    inst = f.schedule_once(admin, a["id"], opens, window)
    return a, inst


def _start(f, emp, inst_id):
    return f.api("POST", f"/exams/{inst_id}/start", emp, 200).json()


def _opt(state, pos, idx):
    return state["questions"][pos]["options"][idx]["id"]


def _save(f, emp, state, pos, idxs, expect=200):
    return f.api("PUT", f"/attempts/{state['attempt']['id']}/answers", emp, expect,
                 headers={"X-Exam-Session": state["session_token"]},
                 json={"attempt_question_id": state["questions"][pos]["id"],
                       "selected_option_ids": [_opt(state, pos, i) for i in idxs]})


# 1, 2 — 15-minute exam started 18:00 ends exactly 18:15 with no grace
def test_fifteen_minute_exam_ends_exactly(f, admin, setup):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    assert st["attempt"]["deadline_at"] == ist(2026, 12, 7, 18, 15).isoformat()
    assert st["attempt"]["deadline_reason"] == "duration"
    assert st["attempt"]["remaining_ms"] == 15 * 60 * 1000


# 3 — earlier window close wins
def test_window_close_precedes_duration(f, admin, setup):
    _, inst = _schedule(f, admin, setup, window=60, duration_minutes=60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    assert st["attempt"]["deadline_at"] == ist(2026, 12, 7, 19, 0).isoformat()


# 4 — starting late does not extend the common closing time
def test_late_start_does_not_extend(f, admin, setup):
    _, inst = _schedule(f, admin, setup, window=60, duration_minutes=60)
    clock.set_now(ist(2026, 12, 7, 18, 45))
    st = _start(f, setup["emp"], inst["id"])
    assert st["attempt"]["deadline_at"] == ist(2026, 12, 7, 19, 0).isoformat()
    assert st["attempt"]["deadline_reason"] == "window_close"
    assert st["attempt"]["remaining_ms"] == 15 * 60 * 1000


def test_cannot_start_before_open_or_after_close(f, admin, setup):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 17, 59, 59))
    f.api("POST", f"/exams/{inst['id']}/start", setup["emp"], 409)
    clock.set_now(ist(2026, 12, 7, 19, 0))
    f.api("POST", f"/exams/{inst['id']}/start", setup["emp"], 409)


# 5, 6, 22 — refresh/network loss/hidden tab never resets or pauses the deadline
def test_resume_keeps_deadline_and_supersedes_old_session(f, admin, setup):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    clock.set_now(ist(2026, 12, 7, 18, 10))
    resumed = f.api("POST", f"/attempts/{st['attempt']['id']}/resume", setup["emp"], 200).json()
    assert resumed["attempt"]["deadline_at"] == st["attempt"]["deadline_at"]
    assert resumed["attempt"]["remaining_ms"] == 5 * 60 * 1000
    # The old tab's token no longer saves answers.
    _save(f, setup["emp"], st, 0, [0], expect=409)
    _save(f, setup["emp"], resumed, 0, [0], expect=200)


# 7, 13, 14, 23 — backend rejects answers at/after the deadline and keeps the last saved answer
def test_answers_rejected_at_and_after_deadline(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    clock.set_now(ist(2026, 12, 7, 18, 14, 59, 999999))
    _save(f, setup["emp"], st, 0, [0])  # last microsecond: accepted
    clock.set_now(ist(2026, 12, 7, 18, 15))
    r = _save(f, setup["emp"], st, 0, [1], expect=410)  # exactly at deadline: rejected
    assert "deadline" in r.json()["detail"]
    clock.set_now(ist(2026, 12, 7, 18, 20))
    _save(f, setup["emp"], st, 0, [2], expect=410)  # late "offline" answer: rejected
    f.api("POST", f"/attempts/{st['attempt']['id']}/navigate", setup["emp"], 410,
          headers={"X-Exam-Session": st["session_token"]}, json={"position": 1, "marked_for_review": True})
    res = f.api("GET", f"/my/results/{st['attempt']['id']}", setup["emp"], 200).json()
    assert res["questions"][0]["selected"] == [_opt(st, 0, 0)]  # first save survived
    assert res["submit_reason"] == "time_expired"


# 8, 9, 10, 11, 12 — free navigation, changing answers, mark for review
def test_free_navigation_and_answer_changes(f, admin, setup):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    hdr = {"X-Exam-Session": st["session_token"]}
    aid = st["attempt"]["id"]
    _save(f, setup["emp"], st, 0, [1])
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 200, headers=hdr, json={"position": 2, "marked_for_review": True})
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 200, headers=hdr, json={"position": 0})  # revisit
    _save(f, setup["emp"], st, 0, [2])
    _save(f, setup["emp"], st, 0, [0])  # final choice
    state = f.api("GET", f"/attempts/{aid}", setup["emp"], 200).json()
    q = state["questions"]
    assert q[0]["answer"]["selected"] == [_opt(st, 0, 0)]
    assert q[2]["answer"]["marked_for_review"] is True and q[2]["answer"]["selected"] == []
    assert q[1]["answer"]["visited"] is False
    assert all("is_correct" not in o for qq in q for o in qq["options"])  # answer key never sent
    f.api("POST", f"/attempts/{aid}/submit", setup["emp"], 200, headers=hdr)
    res = f.api("GET", f"/my/results/{aid}", setup["emp"], 200).json()
    assert res["questions"][0]["outcome"] == "correct"  # latest saved answer is scored


def test_locked_navigation_blocks_going_back(f, admin, setup):
    _, inst = _schedule(f, admin, setup, navigation="locked")
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    hdr = {"X-Exam-Session": st["session_token"]}
    aid = st["attempt"]["id"]
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 200, headers=hdr, json={"position": 1})
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 409, headers=hdr, json={"position": 0})
    _save(f, setup["emp"], st, 0, [0], expect=409)
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 404, headers=hdr, json={"position": 7})  # nonexistent
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 200, headers=hdr, json={"position": 2})


def test_sequential_navigation_blocks_skipping_ahead(f, admin, setup):
    _, inst = _schedule(f, admin, setup, navigation="sequential")
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    hdr = {"X-Exam-Session": st["session_token"]}
    aid = st["attempt"]["id"]
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 409, headers=hdr, json={"position": 2})
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 200, headers=hdr, json={"position": 1})
    f.api("POST", f"/attempts/{aid}/navigate", setup["emp"], 200, headers=hdr, json={"position": 0})  # going back allowed


# 15, 16, 17, 18, 19, 21 — automatic submission by the worker after the browser is closed
def test_worker_auto_submits_and_scores_without_submit(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    _save(f, setup["emp"], st, 0, [0])         # Q1 correct: +2
    _save(f, setup["emp"], st, 1, [0, 2])      # Q2 multi wrong (exact): -0.5
    # Q3 left unanswered: 0. The browser is now closed; nobody calls submit.
    clock.set_now(ist(2026, 12, 7, 18, 15, 3))
    assert exam.expire_due_attempts(db) == 1
    db.expire_all()
    att = db.get(Attempt, st["attempt"]["id"])
    assert att.status == "evaluated" and att.submit_reason == "time_expired"
    assert clock.aware(att.submitted_at) == ist(2026, 12, 7, 18, 15)  # stamped at the exact deadline
    res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == att.id))
    assert res.score == 1.5 and res.max_score == 5
    assert (res.correct_count, res.wrong_count, res.unanswered_count) == (1, 1, 1)
    assert res.percentage == 30.0 and res.passed is False


# 20 — duplicate submissions/retries never create duplicate results
def test_submission_and_evaluation_are_idempotent(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    hdr = {"X-Exam-Session": st["session_token"]}
    aid = st["attempt"]["id"]
    f.api("POST", f"/attempts/{aid}/submit", setup["emp"], 200, headers=hdr)
    f.api("POST", f"/attempts/{aid}/submit", setup["emp"], 200, headers=hdr)
    exam.submit_attempt(db, aid, "time_expired", None)
    evaluation.evaluate_attempt(db, aid)
    exam.expire_due_attempts(db)
    evaluation.evaluate_pending(db)
    assert db.scalar(select(func.count()).select_from(EvaluationResult).where(EvaluationResult.attempt_id == aid)) == 1
    assert db.get(Attempt, aid).submit_reason == "manual"


# 24 — evaluation delay is surfaced as "Evaluation Pending" and recovered by the worker
def test_evaluation_pending_recovers(f, admin, setup, db, monkeypatch):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    real = evaluation.evaluate_attempt
    monkeypatch.setattr(evaluation, "evaluate_attempt", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db hiccup")))
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]})
    r = f.api("GET", f"/my/results/{st['attempt']['id']}", setup["emp"], 200).json()
    assert r["status"] == "submitted" and r["display_status"] == "Submitted – Evaluation Pending"
    monkeypatch.setattr(evaluation, "evaluate_attempt", real)
    evaluation.evaluate_pending(db)
    r = f.api("GET", f"/my/results/{st['attempt']['id']}", setup["emp"], 200).json()
    assert r["status"] == "evaluated" and r["percentage"] is not None


# 25 — retake is a new attempt; the original is untouched
def test_retake_creates_new_attempt(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    _save(f, setup["emp"], st, 0, [1])
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]})
    f.api("POST", f"/exams/{inst['id']}/start", setup["emp"], 409)  # no attempts left
    detail = f.api("GET", f"/instances/{inst['id']}", admin, 200).json()
    asg_id = detail["assignments"][0]["assignment_id"]
    f.api("POST", f"/assignments/{asg_id}/grant-retake", admin, 200, json={"extra_attempts": 1, "reason": "Network outage"})
    clock.set_now(ist(2026, 12, 7, 18, 20))
    st2 = _start(f, setup["emp"], inst["id"])
    assert st2["attempt"]["attempt_number"] == 2 and st2["attempt"]["id"] != st["attempt"]["id"]
    assert st2["attempt"]["deadline_at"] == ist(2026, 12, 7, 18, 35).isoformat()
    orig = db.get(Attempt, st["attempt"]["id"])
    db.refresh(orig)
    assert orig.status == "evaluated"
    first = f.api("GET", f"/my/results/{st['attempt']['id']}", setup["emp"], 200).json()
    assert first["questions"][0]["selected"] == [_opt(st, 0, 1)]


def test_post_submission_answers_locked(f, admin, setup):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]})
    _save(f, setup["emp"], st, 0, [0], expect=410)


def test_other_employee_cannot_touch_attempt(f, admin, setup):
    other = f.user("other@test.local")
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    f.api("GET", f"/attempts/{st['attempt']['id']}", other, 403)
    f.api("GET", f"/my/results/{st['attempt']['id']}", other, 403)
    f.api("POST", f"/exams/{inst['id']}/start", other, 403)  # not assigned


def test_missed_exam_is_recorded(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 19, 0, 1))
    scheduler.close_finished_instances(db)
    mine = f.api("GET", "/my/assessments", setup["emp"], 200).json()["items"]
    assert mine[0]["phase"] == "missed"
    detail = f.api("GET", f"/instances/{inst['id']}", admin, 200).json()
    assert detail["assignments"][0]["status"] == "missed"


def test_result_release_after_close(f, admin, setup):
    _, inst = _schedule(f, admin, setup, result_policy="after_close")
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]})
    r = f.api("GET", f"/my/results/{st['attempt']['id']}", setup["emp"], 200).json()
    assert r["result_visible"] is False and "percentage" not in r
    clock.set_now(ist(2026, 12, 7, 19, 0))
    r = f.api("GET", f"/my/results/{st['attempt']['id']}", setup["emp"], 200).json()
    assert r["result_visible"] is True


# 18, 19 — scoring rules
@pytest.mark.parametrize("qtype,correct,selected,neg_on,mode,penalty,expected", [
    ("single", {1}, {1}, True, "exact", 1, (2, "correct")),
    ("single", {1}, {2}, True, "exact", 1, (-0.5, "wrong")),
    ("single", {1}, {2}, False, "exact", 1, (0, "wrong")),
    ("single", {1}, set(), True, "exact", 1, (0, "unanswered")),
    ("multiple", {1, 2}, {1, 2}, True, "exact", 1, (2, "correct")),
    ("multiple", {1, 2}, {1}, True, "exact", 1, (-0.5, "wrong")),
    ("multiple", {1, 2}, {1}, True, "partial", 1, (1, "partial")),
    ("multiple", {1, 2}, {1, 3}, True, "partial", 1, (0, "wrong")),
    ("multiple", {1, 2}, {1, 3}, True, "partial", 0.5, (0.5, "partial")),
    ("multiple", {1, 2}, {3, 4}, True, "partial", 1, (-0.5, "wrong")),
    ("multiple", {1, 2}, {1, 2, 3}, True, "partial", 1, (1, "partial")),
])
def test_scoring_rules(qtype, correct, selected, neg_on, mode, penalty, expected):
    s = score_question(qtype, 2, 0.5, correct, selected, neg_on, mode, penalty)
    assert (s.earned, s.outcome) == expected


def test_normal_mode_never_uses_devices(f, admin, setup):
    _, inst = _schedule(f, admin, setup)
    f.api("POST", f"/exams/{inst['id']}/device-check", setup["emp"], 400,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    assert st["assessment"]["security"] is None
    f.api("POST", f"/attempts/{st['attempt']['id']}/proctoring-events", setup["emp"], 400, json={"event_type": "tab_switch"})


def test_proctored_requires_devices_and_consent(f, admin, setup):
    _, inst = _schedule(f, admin, setup, mode="proctored")
    clock.set_now(ist(2026, 12, 7, 18, 0))
    f.api("POST", f"/exams/{inst['id']}/start", setup["emp"], 412)
    f.api("POST", f"/exams/{inst['id']}/device-check", setup["emp"], 412,
          json={"camera_ok": True, "microphone_ok": False, "consent_given": True})
    f.api("POST", f"/exams/{inst['id']}/device-check", setup["emp"], 412,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": False})
    f.api("POST", f"/exams/{inst['id']}/start", setup["emp"], 412)
    f.api("POST", f"/exams/{inst['id']}/device-check", setup["emp"], 200,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    st = _start(f, setup["emp"], inst["id"])
    assert st["attempt"]["mode"] == "proctored"


def test_violation_policy_auto_submits_and_queues_review(f, admin, setup, db):
    # Auto-submit happens only because this assessment explicitly enables it.
    _, inst = _schedule(f, admin, setup, mode="proctored", security={"auto_submit": True})
    clock.set_now(ist(2026, 12, 7, 18, 0))
    f.api("POST", f"/exams/{inst['id']}/device-check", setup["emp"], 200,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    st = _start(f, setup["emp"], inst["id"])
    aid = st["attempt"]["id"]
    _save(f, setup["emp"], st, 0, [0])
    acts = [f.api("POST", f"/attempts/{aid}/proctoring-events", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]}, json={"event_type": "tab_switch"}).json()["action"]
            for _ in range(3)]
    assert acts == ["warn", "final_warn", "submit"]
    att = db.get(Attempt, aid)
    db.refresh(att)
    assert att.status == "evaluated" and att.submit_reason == "violation"
    queue = f.api("GET", "/review-queue", admin, 200).json()
    assert any(q["item_type"] == "auto_termination" and q["attempt_id"] == aid for q in queue)
    # Saved answers were still scored.
    res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == aid))
    assert res.correct_count == 1


def test_ai_flags_never_auto_sanction(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup, mode="proctored")
    clock.set_now(ist(2026, 12, 7, 18, 0))
    f.api("POST", f"/exams/{inst['id']}/device-check", setup["emp"], 200,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    st = _start(f, setup["emp"], inst["id"])
    aid = st["attempt"]["id"]
    for _ in range(5):
        r = f.api("POST", f"/attempts/{aid}/proctoring-events", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]}, 
                  json={"event_type": "multiple_faces", "source": "ai", "confidence": 0.82,
                        "explanation": "Two face regions detected"}).json()
        assert r["action"] == "logged"
    assert db.get(Attempt, aid).status == "in_progress"
    q = [x for x in f.api("GET", "/review-queue", admin, 200).json() if x["attempt_id"] == aid]
    assert len(q) == 1 and q[0]["item_type"] == "ai_flag" and "not proof" in q[0]["summary"]


def test_snapshot_capture_success_and_failure_recorded(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup, mode="proctored")
    clock.set_now(ist(2026, 12, 7, 18, 0))
    f.api("POST", f"/exams/{inst['id']}/device-check", setup["emp"], 200,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    st = _start(f, setup["emp"], inst["id"])
    aid = st["attempt"]["id"]
    ev = f.api("POST", f"/attempts/{aid}/proctoring-events", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]}, json={"event_type": "tab_switch"}).json()
    assert ev["snapshot"] is True
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 100
    ok = f.api("POST", f"/attempts/{aid}/snapshots", setup["emp"], 201, headers={"X-Exam-Session": st["session_token"]}, data={"event_id": ev["event_id"], "capture_ok": "true"},
               files={"file": ("s.jpg", jpeg, "image/jpeg")}).json()
    bad = f.api("POST", f"/attempts/{aid}/snapshots", setup["emp"], 201, headers={"X-Exam-Session": st["session_token"]}, 
                data={"capture_ok": "false", "failure_reason": "Camera stream ended"}).json()
    assert ok["capture_ok"] is True and bad["capture_ok"] is False
    # Reviewer can view the image (audited); employee cannot.
    img = f.api("GET", f"/evidence/snapshots/{ok['id']}", admin, 200)
    assert img.content == jpeg
    f.api("GET", f"/evidence/snapshots/{ok['id']}", setup["emp"], 403)
    f.api("GET", f"/evidence/snapshots/{bad['id']}", admin, 404)
    logs = f.api("GET", "/audit-logs?action=evidence.access", admin, 200).json()
    assert logs["total"] == 1


def test_reviewer_adjustment_preserves_original(f, admin, setup, db):
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    _save(f, setup["emp"], st, 0, [0])
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", setup["emp"], 200, headers={"X-Exam-Session": st["session_token"]})
    d = f.api("POST", f"/my/results/{st['attempt']['id']}/disputes", setup["emp"], 201,
              json={"attempt_question_id": st["questions"][2]["id"], "reason": "The statement is ambiguous"}).json()
    f.api("POST", f"/review-queue/{d['id']}/decision", admin, 200,
          json={"decision": "adjusted", "note": "Q3 ambiguous, credit granted", "adjusted_score": 3})
    res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == st["attempt"]["id"]))
    db.refresh(res)
    assert res.original_score == 2 and res.score == 3 and res.review_status == "adjusted"


def test_reminder_and_assignment_emails_are_deduplicated(f, admin, setup, db):
    from app.models import EmailNotificationJob
    _, inst = _schedule(f, admin, setup, reminders_minutes=[1440, 60, 15])
    from app.models import AssessmentSchedule
    for s in db.scalars(select(AssessmentSchedule)):
        scheduler.generate_for_schedule(db, s)
        scheduler.generate_for_schedule(db, s)
    jobs = list(db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id == setup["emp"].id)))
    kinds = sorted(j.template_code for j in jobs)
    # 24h reminder is already in the past at 17:00 for an 18:00 exam; 60 and 15 minute reminders remain.
    assert kinds == ["assessment_assigned", "assessment_reminder", "assessment_reminder"]
    assert min(clock.aware(j.send_after) for j in jobs if j.template_code == "assessment_reminder") == ist(2026, 12, 7, 17, 0)


def test_new_publish_does_not_alter_running_attempt(f, admin, setup, db):
    a, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    f.api("PUT", f"/assessments/{a['id']}", admin, 200, json={
        "name": "Weekly check", "mode": "normal", "targets": {"user_ids": [setup["emp"].id]},
        "settings": {"duration_minutes": 90, "question_ids": setup["qids"][:1]}})
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    st2 = f.api("GET", f"/attempts/{st['attempt']['id']}", setup["emp"], 200).json()
    assert st2["attempt"]["deadline_at"] == st["attempt"]["deadline_at"]
    assert len(st2["questions"]) == 3
    assert timedelta(minutes=15) == (clock.aware(db.get(Attempt, st["attempt"]["id"]).deadline_at) - ist(2026, 12, 7, 18, 0))


# Answer-save checks: owner, active attempt, valid assignment, before deadline, question of the attempt, option of
# the question. Every received save is kept in the answer history and shown to reviewers.
def test_answer_save_checks_and_history(f, admin, setup, db):
    from app.models import AssessmentAssignment, AttemptAnswerHistory
    _, inst = _schedule(f, admin, setup)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, setup["emp"], inst["id"])
    aid = st["attempt"]["id"]
    _save(f, setup["emp"], st, 0, [1])
    clock.set_now(ist(2026, 12, 7, 18, 1))
    _save(f, setup["emp"], st, 0, [0])
    # Not the owner.
    other = f.user("other@test.local", "Other Person")
    f.api("PUT", f"/attempts/{aid}/answers", other, 403, headers={"X-Exam-Session": st["session_token"]},
          json={"attempt_question_id": st["questions"][0]["id"], "selected_option_ids": [_opt(st, 0, 0)]})
    # Question from another attempt / unknown question.
    f.api("PUT", f"/attempts/{aid}/answers", setup["emp"], 404, headers={"X-Exam-Session": st["session_token"]},
          json={"attempt_question_id": 999999, "selected_option_ids": []})
    # Option that belongs to a different question of the same attempt.
    f.api("PUT", f"/attempts/{aid}/answers", setup["emp"], 422, headers={"X-Exam-Session": st["session_token"]},
          json={"attempt_question_id": st["questions"][0]["id"], "selected_option_ids": [_opt(st, 1, 0)]})
    # The assignment the attempt runs under is withdrawn: further saves are refused.
    asg = db.scalar(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst["id"]))
    asg.status = "cancelled"
    db.commit()
    r = _save(f, setup["emp"], st, 1, [0], expect=403)
    assert r.json() == {"detail": "This assessment is no longer assigned to you", "code": "forbidden"}
    asg.status = "in_progress"
    db.commit()
    # After the deadline the save is refused and recorded as not accepted.
    clock.set_now(ist(2026, 12, 7, 18, 15))
    _save(f, setup["emp"], st, 2, [1], expect=410)
    rows = list(db.scalars(select(AttemptAnswerHistory).where(AttemptAnswerHistory.attempt_id == aid)
                           .order_by(AttemptAnswerHistory.id)))
    assert [(r.attempt_question_id, r.accepted) for r in rows] == [
        (st["questions"][0]["id"], True), (st["questions"][0]["id"], True), (st["questions"][2]["id"], False)]
    assert rows[0].selected_option_ids == [_opt(st, 0, 1)] and rows[1].selected_option_ids == [_opt(st, 0, 0)]
    review = f.api("GET", f"/attempts/{aid}/review", admin, 200).json()
    hist = review["answer_history"]
    assert [h["accepted"] for h in hist] == [True, True, False]
    assert hist[0]["position"] == 0 and hist[0]["attempt_question_id"] == st["questions"][0]["id"]
    assert all("saved_at" in h and "selected_option_ids" in h for h in hist)
