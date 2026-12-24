"""TALVO brief §19: Employee Performance & Examination Tracking Centre.

Rules under test: averages use evaluated examinations only (a pending or missed examination is never a zero);
weeks run Monday-Sunday in the organisation's time zone; one result per assigned examination; everything is limited
to the caller's scope; exports carry the same rows as the screen."""
from sqlalchemy import select

from app.core import clock
from app.models import Attempt, EmployeeProfile, EvaluationResult

from .conftest import ist
from .test_dashboards_v2 import _setup, _sit

P = "/performance-centre"


def _round(f, admin, day, sitters: dict, name: str, month=12):
    """One single-question examination on 2026-<month>-<day>. sitters: {user: 0 (right) | 1 (wrong) | None (absent)}."""
    clock.set_now(ist(2026, month, day, 9, 0))
    q = f.question(admin, f"{name}?", ["right", "wrong"], [0])
    a = f.assessment(admin, [q["id"]], [u.id for u in sitters], max_attempts=1, pass_percentage=50)
    inst = f.schedule_once(admin, a["id"], f"2026-{month:02d}-{day:02d}T10:00", 120)
    clock.set_now(ist(2026, month, day, 10, 5))
    for user, answer in sitters.items():
        if answer is not None:
            _sit(f, user, inst["id"], answer)
    return a, inst


def _data(f, admin, db):
    o = _setup(f, admin, db)
    emp, tester = o["emp"], o["tester"]
    _round(f, admin, 24, {emp: 1, tester: 0}, "R1", month=11)   # week of 23 Nov: emp 0%, tester 100%
    _round(f, admin, 1, {emp: 0, tester: None}, "R2")           # week of 30 Nov: emp 100%, tester missed
    _round(f, admin, 7, {tester: None}, "R3")                   # this week, still open: tester pending
    clock.set_now(ist(2026, 12, 7, 10, 30))
    return o


def _rows(out):
    return {r["name"]: r for r in out["items"]}


def test_master_table_counts_scores_and_trend(f, admin, db):
    _data(f, admin, db)
    out = f.api("GET", f"{P}/employees?page=1", admin, 200).json()
    rows = _rows(out)
    e, t = rows["Dev Employee"], rows["QA Employee"]
    assert (e["total"], e["completed"], e["pending"], e["missed"], e["evaluated"]) == (2, 2, 0, 0, 2)
    assert (e["average"], e["highest"], e["lowest"]) == (50.0, 100.0, 0.0)
    assert (e["this_week"], e["last_week"], e["month"]) == (None, 100.0, 100.0)
    assert e["trend"] == "improving" and e["last_exam_at"] and e["department"] == "DevOps"
    # Pending and missed examinations are not zeros: the tester's average is the one evaluated examination.
    assert (t["total"], t["completed"], t["pending"], t["missed"], t["evaluated"]) == (3, 1, 1, 1, 1)
    assert (t["average"], t["highest"], t["lowest"]) == (100.0, 100.0, 100.0)
    assert t["trend"] is None and t["status"] == "pending"
    # Someone with no examinations has no scores at all (not 0%).
    lead = rows["Dept Head"]
    assert lead["total"] == 0 and lead["average"] is None and lead["status"] == "no_exams"
    assert out["total"] == len(out["items"]) >= 3 and out["summary"]["evaluated"] == 3


def test_master_table_filters_sorting_and_paging(f, admin, db):
    o = _data(f, admin, db)
    names = lambda qs: [r["name"] for r in f.api("GET", f"{P}/employees?page=1{qs}", admin, 200).json()["items"]]  # noqa: E731
    assert names(f"&department_id={o['devops']['id']}") == ["Dept Head", "Dev Employee"]
    assert names("&q=qa") == ["QA Employee"]
    assert names("&min_score=60") == ["QA Employee"]
    assert names("&max_score=60") == ["Dev Employee"]
    assert names("&trend=improving") == ["Dev Employee"]
    assert names("&status=pending") == ["QA Employee"]
    assert names("&sort=average&order=desc")[:2] == ["QA Employee", "Dev Employee"]
    assert names("&sort=missed&order=desc")[0] == "QA Employee"
    assert names("&start=2026-12-01&end=2026-12-06&sort=average&order=desc")[0] == "Dev Employee"  # only R2 in range
    page = f.api("GET", f"{P}/employees?page=2&page_size=2&sort=name", admin, 200).json()
    assert page["page"] == 2 and page["total"] >= 3 and len(page["items"]) == page["total"] - 2
    f.api("GET", f"{P}/employees?page=1&sort=password", admin, 422)


def test_scope_and_permissions(f, admin, db):
    o = _data(f, admin, db)
    f.api("GET", f"{P}/employees?page=1", o["emp"], 403)
    f.api("GET", f"{P}/weekly", o["emp"], 403)
    f.api("GET", f"{P}/matrix", o["emp"], 403)
    f.api("GET", f"{P}/employees/{o['tester'].id}", o["emp"], 403)
    # A department head sees their department only, and cannot open someone outside it.
    seen = _rows(f.api("GET", f"{P}/employees?page=1", o["lead"], 200).json())
    assert "Dev Employee" in seen and "QA Employee" not in seen
    f.api("GET", f"{P}/employees/{o['emp'].id}", o["lead"], 200)
    f.api("GET", f"{P}/employees/{o['tester'].id}", o["lead"], 404)


def test_weekly_view_for_any_week(f, admin, db):
    _data(f, admin, db)
    out = f.api("GET", f"{P}/weekly?week=2026-12-03&page=1", admin, 200).json()
    assert (out["week_start"], out["week_end"]) == ("2026-11-30", "2026-12-06")
    assert (out["previous_week"], out["next_week"]) == ("2026-11-23", "2026-12-07")
    rows = _rows(out)
    e, t = rows["Dev Employee"], rows["QA Employee"]
    assert (e["assigned"], e["completed"], e["pending"], e["missed"]) == (1, 1, 0, 0)
    assert (e["marks"], e["max_marks"], e["average"], e["previous"], e["change"]) == (1.0, 1.0, 100.0, 0.0, 100.0)
    assert (t["assigned"], t["completed"], t["missed"], t["average"], t["previous"], t["change"]) == (1, 0, 1, None, 100.0, None)
    # No week given: the current week, in the organisation's time zone.
    now = f.api("GET", f"{P}/weekly", admin, 200).json()
    assert now["week_start"] == "2026-12-07" and _rows(now)["QA Employee"]["pending"] == 1
    f.api("GET", f"{P}/weekly?week=yesterday", admin, 422)


def test_score_matrix_weekly_monthly_quarterly(f, admin, db):
    _data(f, admin, db)
    w = f.api("GET", f"{P}/matrix?granularity=week&month=2026-12", admin, 200).json()
    assert [c["start"] for c in w["columns"]] == ["2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21", "2026-12-28"]
    e = _rows(w)["Dev Employee"]
    assert [c["average"] for c in e["cells"]] == [100.0, None, None, None, None] and e["cells"][0]["count"] == 1
    assert e["overall"] == 100.0 and w["overall_label"] == "December 2026"   # the month only: R1 (November) is outside
    m = f.api("GET", f"{P}/matrix?granularity=month&year=2026", admin, 200).json()
    assert len(m["columns"]) == 12 and m["columns"][10]["label"] == "Nov"
    e = _rows(m)["Dev Employee"]
    assert (e["cells"][10]["average"], e["cells"][11]["average"], e["overall"]) == (0.0, 100.0, 50.0)
    q = f.api("GET", f"{P}/matrix?granularity=quarter&year=2026", admin, 200).json()
    assert [c["label"] for c in q["columns"]] == ["Q1", "Q2", "Q3", "Q4"]
    assert _rows(q)["Dev Employee"]["cells"][3] == {"average": 50.0, "count": 2}
    f.api("GET", f"{P}/matrix?granularity=day", admin, 422)


def test_employee_profile_and_complete_history(f, admin, db):
    o = _data(f, admin, db)
    out = f.api("GET", f"{P}/employees/{o['tester'].id}", admin, 200).json()
    assert out["employee"]["name"] == "QA Employee" and out["employee"]["department"] == "QA"
    s = out["summary"]
    assert (s["total"], s["completed"], s["pending"], s["missed"], s["average"], s["evaluated"]) == (3, 1, 1, 1, 100.0, 1)
    hist = out["history"]["items"]
    assert [h["status"] for h in hist] == ["pending", "missed", "completed"]  # newest first
    done = hist[2]
    assert (done["marks"], done["total_marks"], done["percentage"], done["result"]) == (1.0, 1.0, 100.0, "pass")
    assert done["attempt_id"] and done["attempted_at"] and done["duration_seconds"] is not None
    assert hist[0]["percentage"] is None and hist[0]["marks"] is None and hist[1]["result"] is None
    assert all(h["examination"] and h["scheduled_at"] and h["assigned_at"] for h in hist)
    assert len(out["weekly"]) == 12 and out["weekly"][-1]["start"] == "2026-12-07"
    assert len(out["monthly"]) == 12 and out["monthly"][-1]["label"] == "Dec 2026"
    assert [w["average"] for w in out["weekly"] if w["start"] == "2026-11-23"] == [100.0]


def test_exports_match_the_filters(f, admin, db):
    o = _data(f, admin, db)
    r = f.api("GET", f"{P}/employees?format=csv&department_id={o['devops']['id']}", admin, 200)
    assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    text = r.text
    assert text.splitlines()[0].startswith("TALVO") and "Dev Employee" in text and "QA Employee" not in text
    w = f.api("GET", f"{P}/weekly?format=csv&week=2026-12-01", admin, 200).text
    assert "2026-11-30" in w.splitlines()[0] and "QA Employee" in w
    m = f.api("GET", f"{P}/matrix?format=csv&granularity=month&year=2026", admin, 200).text
    assert "Nov" in m and "Dev Employee" in m
    h = f.api("GET", f"{P}/employees/{o['tester'].id}?format=csv", admin, 200).text
    assert h.count("Weekly check") == 3 and "missed" in h.lower()
    f.api("GET", f"{P}/employees?format=csv", o["emp"], 403)


def test_dashboard_summary_kpis_activity_and_comparison(f, admin, db):
    o = _data(f, admin, db)
    out = f.api("GET", f"{P}/summary?start=2026-11-30&end=2026-12-07", admin, 200).json()
    k = out["kpis"]
    assert k["employees"] >= 3 and k["active_employees"] == k["employees"]
    assert (k["examinations"], k["completed"], k["upcoming"]) == (2, 1, 0)      # R2 and R3 fall in the period
    assert (k["average"], k["evaluated"]) == (100.0, 1)                          # only the employee's R2 was evaluated
    # The 8 days before the period hold R1: two completed, average 50.
    assert out["previous"] == {"start": "2026-11-22", "end": "2026-11-29", "conducted": 1, "completed": 2, "average": 50.0, "evaluated": 2}
    assert out["activity"] == {"scheduled": 0, "available": 1, "in_progress": 0, "completed": 1, "missed": 1}
    assert [b["count"] for b in out["distribution"]] == [0, 0, 0, 1] and out["distribution"][3]["label"] == "85–100%"
    assert len(out["weekly"]) == 12 and len(out["monthly"]) == 12
    assert [w["average"] for w in out["weekly"][-3:]] == [50.0, 100.0, None]
    names = [e["name"] for e in out["employees"]]
    assert names == ["Dev Employee"] and out["employees"][0]["average"] == 100.0  # evaluated in the period, best first
    assert out["flags"] == {"total": 0, "tab_switch": 0, "camera": 0, "microphone": 0, "other": 0, "pending_review": 0}
    # Filters narrow every figure; a department head sees only their department; employees are refused.
    one = f.api("GET", f"{P}/summary?start=2026-11-30&end=2026-12-07&department_id={o['qa']['id']}", admin, 200).json()
    assert one["kpis"]["average"] is None and one["activity"]["missed"] == 1 and one["activity"]["completed"] == 0
    lead = f.api("GET", f"{P}/summary?start=2026-11-30&end=2026-12-07", o["lead"], 200).json()
    assert lead["activity"] == {"scheduled": 0, "available": 0, "in_progress": 0, "completed": 1, "missed": 0}
    assert lead["flags"]["total"] == 0   # department heads hold integrity access, limited to their own team
    f.api("GET", f"{P}/summary", o["emp"], 403)
    f.api("GET", f"{P}/summary?start=2026-12-07&end=2026-11-30", admin, 422)


def test_my_weekly_performance_is_my_own_and_hides_unreleased_results(f, admin, db):
    o = _data(f, admin, db)
    out = f.api("GET", "/dashboard/me/progress", o["emp"], 200).json()
    assert out["counts"] == {"upcoming": 0, "available": 0, "in_progress": 0, "completed": 2, "missed": 0}
    assert [w["average"] for w in out["weekly"][-3:]] == [0.0, 100.0, None] and len(out["monthly"]) == 12
    assert out["summary"]["average"] == 50.0 and out["summary"]["evaluated"] == 2 and out["summary"]["trend"] == "improving"
    t = f.api("GET", "/dashboard/me/progress", o["tester"], 200).json()
    assert t["counts"] == {"upcoming": 0, "available": 1, "in_progress": 0, "completed": 1, "missed": 1}
    # A result that is not released to the employee yet is counted as completed but carries no score.
    clock.set_now(ist(2026, 12, 8, 9, 0))
    q = f.question(admin, "Held?", ["right", "wrong"], [0])
    a = f.assessment(admin, [q["id"]], [o["emp"].id], max_attempts=1, result_policy="manual")
    inst = f.schedule_once(admin, a["id"], "2026-12-08T10:00", 120)
    clock.set_now(ist(2026, 12, 8, 10, 5))
    _sit(f, o["emp"], inst["id"], 1)
    held = f.api("GET", "/dashboard/me/progress", o["emp"], 200).json()
    assert held["counts"]["completed"] == 3 and held["summary"]["evaluated"] == 2 and held["weekly"][-1]["average"] is None
    # The administrator's view does include it.
    assert f.api("GET", f"{P}/employees/{o['emp'].id}", admin, 200).json()["summary"]["evaluated"] == 3


def test_results_only_roles_get_the_scope_of_the_permission_they_hold(f, admin, db):
    """Review 9 Dec: scope follows the permission that let the caller in, and assignment-scoped reviewers are refused."""
    o = _data(f, admin, db)
    reviewer = f.user("perf@test.local", "Perf Reviewer", roles=("performance_reviewer",))
    seen = _rows(f.api("GET", f"{P}/employees?page=1", reviewer, 200).json())
    assert "Dev Employee" in seen and "QA Employee" in seen
    examiner = f.user("exam@test.local", "Exam Reviewer", roles=("exam_reviewer",), department_id=o["qa"]["id"])
    db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == o["tester"].id)).manager_id = examiner.id
    db.commit()
    for path in ("employees?page=1", "weekly", "matrix", "summary", f"employees/{o['tester'].id}", "options"):
        f.api("GET", f"{P}/{path}", examiner, 403)


def test_a_result_with_no_marks_available_is_not_a_zero(f, admin, db):
    o = _data(f, admin, db)
    att = db.scalar(select(Attempt).where(Attempt.user_id == o["emp"].id).order_by(Attempt.id))   # R1, scored 0 of 1
    res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == att.id))
    res.max_score, res.score, res.percentage = 0, 0, 0
    db.commit()
    e = _rows(f.api("GET", f"{P}/employees?page=1", admin, 200).json())["Dev Employee"]
    assert (e["completed"], e["evaluated"], e["average"], e["lowest"]) == (2, 1, 100.0, 100.0)


def test_filter_options_list_modules_and_examinations_in_scope(f, admin, db):
    o = _data(f, admin, db)
    out = f.api("GET", f"{P}/options", admin, 200).json()
    assert len(out["examinations"]) == 3 and {x["name"] for x in out["examinations"]} == {"Weekly check"}
    assert out["modules"] == []
    lead = f.api("GET", f"{P}/options", o["lead"], 200).json()
    assert len(lead["examinations"]) == 2          # R3 was assigned to the tester only
    f.api("GET", f"{P}/options", o["emp"], 403)
