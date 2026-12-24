"""Administrator dashboard: internal people only, every filter honoured, and one table that answers who needs what."""
from sqlalchemy import select

from app.core import clock
from app.models import Attempt, EmployeeProfile, EmployeeSkillProfile, ProctoringEvent, Skill

from .conftest import ist
from .test_performance_centre import _data, _round, _rows
from .test_dashboards_v2 import _setup

HOME = "/dashboard/home"
TABLE = "/performance-centre/employees?page=1"


def test_a_recruitment_examination_is_not_on_the_employee_dashboard(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    s = Skill(name="Docker")
    db.add(s)
    db.commit()
    for i in range(6):
        f.question(admin, f"Docker item{i} alpha{i} omega{i} docker{i}", ["right", "wrong"], [0], skill_id=s.id)
    j = f.api("POST", "/recruitment/jobs", admin, 201, json={"title": "Engineer", "skills": [{"skill_id": s.id}]}).json()
    f.api("POST", f"/recruitment/jobs/{j['id']}/candidates", admin, 200,
          json={"candidates": [{"full_name": "Cara", "email": "cara@example.org"}]})
    f.api("POST", f"/recruitment/jobs/{j['id']}/assessment", admin, 201,
          json={"name": "Hiring test", "question_count": 2, "duration_minutes": 20, "window_hours": 24})
    emp = f.user("e@test.local")
    q = f.question(admin, "Internal?", ["right", "wrong"], [0])
    a = f.assessment(admin, [q["id"]], [emp.id])
    f.schedule_once(admin, a["id"], "2026-12-08T10:00", 60)
    o = f.api("GET", HOME, admin, 200).json()
    names = [x["assessment"] for part in ("running", "upcoming") for x in o["overview"]["sessions"][part]]
    assert names == ["Weekly check"]
    assert o["summary"]["kpis"]["employees"] == 2  # the administrator and the employee, not the candidate


def test_the_designation_filter_reaches_every_figure(f, admin, db):
    o = _data(f, admin, db)
    d = f.api("POST", "/designations", admin, 201, json={"name": "Lead tester"}).json()["id"]
    db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == o["tester"].id)).designation_id = d
    db.commit()
    out = f.api("GET", f"{HOME}?designation_id={d}&start=2026-11-01&end=2026-12-07", admin, 200).json()
    assert out["summary"]["kpis"]["employees"] == 1 and out["summary"]["kpis"]["average"] == 100.0
    assert out["analytics"]["kpis"]["average_percent"] == 100.0
    assert set(_rows(f.api("GET", f"{TABLE}&designation_id={d}", admin, 200).json())) == {"QA Employee"}


def test_completion_by_week_and_month(f, admin, db):
    _data(f, admin, db)
    s = f.api("GET", "/performance-centre/summary?start=2026-11-01&end=2026-12-07", admin, 200).json()
    weeks = {w["start"]: (w["assigned"], w["completed"], w["missed"]) for w in s["weekly"]}
    assert weeks["2026-11-23"] == (2, 2, 0) and weeks["2026-11-30"] == (2, 1, 1) and weeks["2026-12-07"] == (1, 0, 0)
    months = {m["start"]: (m["assigned"], m["completed"], m["missed"]) for m in s["monthly"]}
    assert months["2026-11-01"] == (2, 2, 0) and months["2026-12-01"] == (3, 1, 1)


def test_the_employee_table_shows_latest_score_verified_level_and_flags(f, admin, db):
    o = _data(f, admin, db)
    emp = o["emp"]
    db.add(EmployeeSkillProfile(user_id=emp.id, skill_id=o["linux"]["id"], current_level=3, self_rating=5))
    att = db.scalars(select(Attempt).where(Attempt.user_id == emp.id)).first()
    db.add(ProctoringEvent(attempt_id=att.id, instance_id=att.instance_id, user_id=emp.id, event_type="tab_switch",
                           severity="high", at=clock.now()))
    db.commit()
    rows = _rows(f.api("GET", TABLE, admin, 200).json())
    e, t = rows["Dev Employee"], rows["QA Employee"]
    assert e["latest"] == 100.0 and t["latest"] == 100.0
    assert e["verified_level"] == 3.0 and e["verified_skills"] == 1  # never the self-rating
    assert t["verified_level"] is None and t["flags"] == 0
    assert e["flags"] == 1 and e["flags_open"] == 1
    lead_view = _rows(f.api("GET", TABLE, o["lead"], 200).json())
    assert set(lead_view) == {"Dev Employee"}


def test_the_skill_filter_shows_only_that_skill(f, admin, db):
    o = _setup(f, admin, db)
    clock.set_now(ist(2026, 12, 7, 9, 0))
    q1 = f.question(admin, "Linux one?", ["right", "wrong"], [0], skill_id=o["linux"]["id"])
    a = f.assessment(admin, [q1["id"]], [o["emp"].id], pass_percentage=50)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    from .test_dashboards_v2 import _sit
    _sit(f, o["emp"], inst["id"], 0)
    _round(f, admin, 8, {o["emp"]: 1, o["tester"]: 0}, "Other")   # no skill
    out = _rows(f.api("GET", f"{TABLE}&skill_id={o['linux']['id']}", admin, 200).json())
    assert set(out) == {"Dev Employee"} and out["Dev Employee"]["average"] == 100.0 and out["Dev Employee"]["evaluated"] == 1


def test_summary_completion_skills_progress_and_flag_weeks(f, admin, db):
    o = _data(f, admin, db)
    att = db.scalars(select(Attempt).where(Attempt.user_id == o["emp"].id)).first()
    for status in ("pending", "confirmed"):
        db.add(ProctoringEvent(attempt_id=att.id, instance_id=att.instance_id, user_id=o["emp"].id, event_type="tab_switch",
                               severity="high", at=clock.now(), review_status=status))
    db.commit()
    s = f.api("GET", "/performance-centre/summary?start=2026-11-01&end=2026-12-07", admin, 200).json()
    k = s["kpis"]
    assert (k["conducted"], k["completion_rate"]) == (3, 75.0)  # three rounds have started; 3 of the 4 papers whose time is over
    over = [(d["completed"], d["completion"]) for d in s["departments"] if d["completion"] is not None]
    assert sum(c for c, _ in over) == 3 and {p for _, p in over} == {100.0, 50.0}  # the same rule per department
    now = s["flag_weeks"][-1]
    assert (now["raised"], now["reviewed"]) == (2, 1)
    assert {"label", "improved", "steady", "fell"} <= set(s["progress"][-1])



def test_summary_of_one_skill_and_the_skill_bands(f, admin, db):
    from .test_dashboards_v2 import _sit
    o = _setup(f, admin, db)
    clock.set_now(ist(2026, 12, 7, 9, 0))
    linux = o["linux"]["id"]
    q1 = f.question(admin, "Linux one?", ["right", "wrong"], [0], skill_id=linux)
    a = f.assessment(admin, [q1["id"]], [o["emp"].id, o["tester"].id], pass_percentage=50)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    _sit(f, o["emp"], inst["id"], 0)
    _sit(f, o["tester"], inst["id"], 1)
    _round(f, admin, 8, {o["emp"]: 1}, "Other")
    s = f.api("GET", "/performance-centre/summary", admin, 200).json()
    assert s["skills"] == [{"skill_id": linux, "skill": "Linux", "average": 50.0, "employees": 2, "strong": 1, "developing": 0, "needs_work": 1}]
    one = f.api("GET", f"/performance-centre/summary?skill_id={linux}", admin, 200).json()
    assert one["kpis"]["average"] == 50.0 and one["kpis"]["evaluated"] == 2
    assert one["kpis"]["completion_rate"] is None  # an examination not taken says nothing about one skill


def test_analytics_never_count_a_candidate(f, admin, db):
    from app.models import User
    o = _data(f, admin, db)
    before = f.api("GET", "/dashboard/analytics?start=2026-11-01&end=2026-12-07", admin, 200).json()["kpis"]
    # The same person as an external candidate: no employee profile.
    db.delete(db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == o["tester"].id)))
    db.get(User, o["tester"].id).status = "candidate"
    db.commit()
    after = f.api("GET", "/dashboard/analytics?start=2026-11-01&end=2026-12-07", admin, 200).json()["kpis"]
    assert after["completed"] < before["completed"] and after["average_percent"] != before["average_percent"]
