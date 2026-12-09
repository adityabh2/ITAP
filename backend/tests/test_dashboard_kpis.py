"""Home-page KPIs: /dashboard/kpis (scope, monthly series, exam outcome, upcoming sessions)."""
from app.core import clock

from .conftest import ist
from .test_dashboards_v2 import _setup


def _sit(f, user, inst_id, answer: str):
    """Start, pick the option whose text is `answer` (options are shuffled per candidate), and submit."""
    st = f.api("POST", f"/exams/{inst_id}/start", user, 200).json()
    hdr = {"X-Exam-Session": st["session_token"]}
    q = st["questions"][0]
    opt = next(o for o in q["options"] if answer in (o.get("text"), o.get("option_text"), o.get("label")))
    f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", user, 200, headers=hdr,
          json={"attempt_question_id": q["id"], "selected_option_ids": [opt["id"]]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", user, 200, headers=hdr)


def test_kpis_permissions_series_and_outcome(f, admin, db):
    o = _setup(f, admin, db)
    f.api("GET", "/dashboard/kpis", o["emp"], 403)
    f.api("GET", "/dashboard/kpis?month=2026-13", admin, 422)

    out = f.api("GET", "/dashboard/kpis", admin, 200).json()
    assert out["month"] == "2026-12" and out["months"][0] == "2026-07" and len(out["months"]) == 6
    assert out["headcount"]["value"] >= 4 and len(out["headcount"]["series"]) == 6
    assert out["new_people"]["value"] >= 4  # accounts created this month (no joining dates given)
    assert out["outcome"]["total"] == 0 and out["outcome"]["pass_rate"] is None
    assert out["average_score"]["value"] is None and out["completion_rate"] is None

    q = f.question(admin, "Two plus two?", ["4", "5"], [0], skill_id=o["linux"]["id"])
    a = f.api("POST", "/assessments", admin, 201, json={
        "name": "KPI check", "settings": {"duration_minutes": 10, "question_ids": [q["id"]], "reminders_minutes": [],
                                          "pass_percentage": 50},
        "targets": {"user_ids": [o["emp"].id, o["tester"].id]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)

    upcoming = f.api("GET", "/dashboard/kpis", admin, 200).json()["upcoming"]
    assert [(s["id"], s["assignees"]) for s in upcoming] == [(inst["id"], 2)]

    clock.set_now(ist(2026, 12, 7, 10, 5))
    _sit(f, o["emp"], inst["id"], "4")    # right answer: passes
    _sit(f, o["tester"], inst["id"], "5")  # wrong answer: fails
    out = f.api("GET", "/dashboard/kpis", admin, 200).json()
    assert out["outcome"]["passed"] == 1 and out["outcome"]["failed"] == 1 and out["outcome"]["pass_rate"] == 50.0
    assert out["exams_completed"]["value"] == 2 and out["average_score"]["value"] == 50.0
    assert sum(d["completed"] for d in out["activity"]) == 2 and sum(d["passed"] for d in out["activity"]) == 1
    assert out["activity"][-1]["date"] == "2026-12-07"

    # A department head sees only their own people.
    team = f.api("GET", "/dashboard/kpis", o["lead"], 200).json()
    assert team["outcome"]["total"] == 1 and team["outcome"]["passed"] == 1

    # An earlier month is a different window with nothing in it.
    past = f.api("GET", "/dashboard/kpis?month=2026-10", admin, 200).json()
    assert past["month"] == "2026-10" and past["exams_completed"]["value"] == 0

