"""The examination control centre, the Examination Administrator role and the log of AI calls."""
from datetime import timedelta

import httpx
from sqlalchemy import select

from app.core import clock
from app.integrations.ai import gemini, usage
from app.models import AiCall, ProctoringEvent

from .test_gemini_provider import _Resp, calls, keys  # noqa: F401
from .test_integrity_policy import setup  # noqa: F401
from .test_integrity_policy import _start, ist


def _control(f, who, expect=200, **q):
    extra = "".join(f"&{k}={v}" for k, v in q.items())
    return f.api("GET", f"/dashboard/home?sections=control{extra}", who, expect).json()["control"]


def test_it_counts_what_runs_what_is_flagged_and_who_is_writing(f, admin, setup, db):  # noqa: F811
    clock.set_now(ist(2026, 12, 7, 9, 0))
    before = _control(f, admin)
    assert before["kpis"]["active"] == 0 and before["kpis"]["upcoming"] == 1 and before["live"] == []
    row = before["upcoming"][0]
    assert row["participants"] >= 1 and row["duration_minutes"] and row["name"]
    clock.set_now(ist(2026, 12, 7, 10, 1))
    attempt = _start(f, setup["e1"], setup["inst"])["attempt"]["id"]
    db.add(ProctoringEvent(attempt_id=attempt, user_id=setup["e1"].id, event_type="camera_lost", severity="high", action_taken="warn", at=clock.now(), details={}))
    db.commit()
    now = _control(f, admin)
    k, live = now["kpis"], now["live"][0]
    assert (k["active"], k["upcoming"], k["writing_now"], k["flagged_sessions"]) == (1, 0, 1, 1)
    assert k["pending_reviews"] >= 1 and k["pending_attempts"] == live["participants"]
    assert live["in_progress"] == 1 and live["interruptions"] == 1 and live["alerts"] >= 1
    clock.set_now(clock.now() + timedelta(days=30))
    later = _control(f, admin)
    assert later["kpis"]["active"] == 0 and later["live"] == []


def test_the_examination_administrator_monitors_and_reviews_but_runs_no_people(f, admin, setup):  # noqa: F811
    boss = f.user("exams@test.local", roles=("assessment_manager",))
    assert _control(f, boss)["kpis"]["pending_reviews"] is not None
    for path in ("/security/live", "/security/overview", "/security/incidents", "/review-queue"):
        f.api("GET", path, boss, 200)
    for path in ("/ai/usage", "/ai/settings"):
        f.api("GET", path, boss, 403)
    f.api("POST", "/employees", boss, 403, json={})
    hr = f.user("hr1@test.local", roles=("hr_manager",))
    assert _control(f, hr) is None   # HR has no examination control centre


def test_the_department_filter_and_a_wrong_period(f, admin, setup):  # noqa: F811
    clock.set_now(ist(2026, 12, 7, 9, 0))
    assert _control(f, admin, department_id=99999)["kpis"]["upcoming"] == 0
    f.api("GET", "/dashboard/home?sections=control&start=2026-12-08&end=2026-12-01", admin, 422)


def test_ai_calls_are_counted_with_their_errors_but_never_their_text(f, admin, db, keys, calls, monkeypatch):  # noqa: F811
    usage._waiting.clear()
    monkeypatch.setattr(gemini, "PAUSE", 0)
    keys(gemini_key="g-test")
    calls.reply._body["usage"] = {"total_input_tokens": 12, "total_output_tokens": 3}
    assert gemini.complete("s", "very private words", max_tokens=5, timeout=5, purpose="resume") == "ok"
    calls.reply = _Resp({"error": {}}, code=503)
    sent = len(calls.sent)
    assert gemini.complete("s", "p", max_tokens=5, timeout=5) is None and len(calls.sent) == sent + 2      # busy: once more, then the fallback
    calls.reply = httpx.ReadTimeout("slow")
    sent = len(calls.sent)
    assert gemini.complete("s", "p", max_tokens=5, timeout=5) is None and len(calls.sent) == sent + 1      # a slow call is not repeated
    out = f.api("GET", "/ai/usage", admin, 200).json()
    by = {p["purpose"]: p for p in out["purposes"]}
    assert by["resume"]["calls"] == 1 and by["resume"]["failed"] == 0 and by["resume"]["tokens"] == 15
    assert by["questions"]["calls"] == 2 and by["questions"]["failed"] == 2 and out["last_error"]["error"] == "ReadTimeout"
    rows = list(db.scalars(select(AiCall).order_by(AiCall.id)))
    assert [r.error for r in rows] == [None, "HTTP 503", "ReadTimeout"] and rows[1].tries == 2
    assert "private" not in str([vars(r) for r in rows])


def test_a_question_remembers_when_a_person_last_reviewed_it(f, admin):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    qid = f.api("POST", "/questions", admin, 201, json={"qtype": "single", "title": "What does a switch do?", "difficulty": "easy", "marks": 1,
                  "options": [{"text": "Forwards frames", "is_correct": True}, {"text": "Prints paper", "is_correct": False}]}).json()["id"]
    clock.set_now(ist(2027, 6, 7, 9, 0))
    out = f.api("POST", f"/questions/{qid}/reviewed", admin, 200).json()
    assert out["reviewed_at"].startswith("2027-06-07")
    row = next(x for x in f.api("GET", "/questions", admin, 200).json()["items"] if x["id"] == qid)
    assert row["last_used_at"] is None and row["reviewed_at"] == out["reviewed_at"]
    f.api("POST", f"/questions/{qid}/archive", admin, 200)
    f.api("POST", f"/questions/{qid}/reviewed", admin, 409)


def test_topic_templates_start_with_the_matching_skills(f, admin):
    sid = f.api("POST", "/skills", admin, 201, json={"name": "Networking"}).json()["id"]
    got = {t["key"]: t for t in f.api("GET", "/assessment-templates", admin, 200).json()}
    assert got["networking"]["skill_ids"] == [sid] and got["cctv_technical"]["skill_ids"] == []
    assert got["fortnightly_department"]["mode"] == "proctored"
