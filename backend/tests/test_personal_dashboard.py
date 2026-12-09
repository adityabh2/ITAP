"""Employee dashboard data: own marks, skills over time, monthly results, summary and simple flag notices
(plan 2026-12-07 dashboards, Task 2). Only results visible to the employee count."""
from datetime import datetime, timezone

from sqlalchemy import update

from app.models import Attempt, EvaluationResult

from .test_integrity_api import world  # noqa: F401  (fixture)
from .test_learning import org  # noqa: F401  (fixture)
from .test_modules_workflow import _sit_two, _two_skill_exam


def _marks(f, user, qs=""):
    return f.api("GET", f"/my/performance/marks{qs}", user, 200).json()


def _hidden_exam(f, admin, org):  # noqa: F811
    qa = f.question(admin, "Refund window two?", ["right", "wrong"], [0], skill_id=org.skill.id)
    qb = f.question(admin, "Ledger order two?", ["right", "wrong"], [0], skill_id=org.other_skill.id)
    return f.assessment(admin, [qa["id"], qb["id"]], [org.priya.id], max_attempts=1, show_correct_answers=False,
                        result_policy="manual")


def test_marks_points_only_visible_results(f, admin, db, org):  # noqa: F811
    a = _two_skill_exam(f, admin, org)
    first = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    h = _hidden_exam(f, admin, org)
    second = _sit_two(f, admin, org, h["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "right"})
    out = _marks(f, org.priya)
    assert [p["attempt_id"] for p in out["points"]] == [first]
    res = db.query(EvaluationResult).filter_by(attempt_id=first).one()
    p = out["points"][0]
    assert (p["score"], p["max_score"], p["percent"], p["passed"]) == (res.score, res.max_score, res.percentage,
                                                                        res.passed)
    assert p["assessment"] == "Weekly check" and p["pass_percent"] is not None and out["average"] == res.percentage
    inst = db.get(Attempt, second).instance_id
    f.api("POST", f"/instances/{inst}/release-results", admin, 200)
    assert [p["attempt_id"] for p in _marks(f, org.priya)["points"]] == [first, second]
    assert _marks(f, org.raj)["points"] == []  # someone else's results never appear


def test_marks_skip_zero_max(f, admin, db, org):  # noqa: F811
    a = _two_skill_exam(f, admin, org)
    aid = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    db.execute(update(EvaluationResult).where(EvaluationResult.attempt_id == aid).values(max_score=0))
    db.commit()
    out = _marks(f, org.priya)
    assert out["points"] == [] and out["average"] is None and out["change"] is None


def test_marks_date_filter_uses_org_timezone(f, admin, db, org):  # noqa: F811
    a = _two_skill_exam(f, admin, org)
    aid = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    # 00:30 on 1 Dec in India = 19:00 UTC on 30 Nov
    db.execute(update(Attempt).where(Attempt.id == aid).values(
        submitted_at=datetime(2026, 11, 30, 19, 0, tzinfo=timezone.utc)))
    db.commit()
    assert len(_marks(f, org.priya, "?start=2026-12-01")["points"]) == 1
    assert _marks(f, org.priya, "?end=2026-11-30")["points"] == []


def test_skills_series_and_change(f, admin, db, org):  # noqa: F811
    a = _two_skill_exam(f, admin, org)
    first = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "wrong", org.other_skill.id: "wrong"})
    db.execute(update(Attempt).where(Attempt.id == first).values(
        submitted_at=datetime(2026, 11, 20, 6, 0, tzinfo=timezone.utc)))
    db.commit()
    b = _hidden_exam(f, admin, org)
    second = _sit_two(f, admin, org, b["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    f.api("POST", f"/instances/{db.get(Attempt, second).instance_id}/release-results", admin, 200)
    rows = {r["skill"]: r for r in f.api("GET", "/my/performance/skills", org.priya, 200).json()}
    refund = rows["Refund handling"]
    assert (refund["first"], refund["latest"], refund["change"], refund["attempts"]) == (0, 100, 100, 2)
    assert [s["month"] for s in refund["series"]] == ["2026-11", "2026-12"]
    assert rows["Ledgers"]["latest"] == 0


def test_monthly_counts_include_empty_months(f, admin, db, org):  # noqa: F811
    a = _two_skill_exam(f, admin, org)
    aid = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "right"})
    rows = f.api("GET", "/my/performance/monthly?months=6", org.priya, 200).json()
    assert [r["month"] for r in rows] == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    passed = db.query(EvaluationResult).filter_by(attempt_id=aid).one().passed
    assert rows[-1] == {"month": "2026-12", "completed": 1, "passed": int(passed), "pass_rate": 100.0 if passed else 0.0}
    assert all(r["completed"] == 0 and r["pass_rate"] is None for r in rows[:-1])


def test_summary_matches_points(f, admin, db, org):  # noqa: F811
    a = _two_skill_exam(f, admin, org)
    _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    q = f.question(admin, "Open one", ["A", "B"], [0])
    pend = f.assessment(admin, [q["id"]], [org.priya.id])
    f.schedule_once(admin, pend["id"], "2026-12-07T10:00", 120)
    s = f.api("GET", "/my/performance/summary", org.priya, 200).json()
    pts = _marks(f, org.priya)["points"]
    assert s["total_assessments"] == len(pts) == 1
    assert s["average_percent"] == pts[0]["percent"] and s["highest_percent"] == pts[0]["percent"]
    assert s["average_marks"] == pts[0]["score"] and s["passed"] + s["failed"] == 1
    assert s["pending_assessments"] == 1
    assert set(s) >= {"completed_modules", "total_modules", "skill_progress"}


def test_flags_notice_simple_and_own_only(f, admin, world):  # noqa: F811
    ea, eb = world["ea"], world["eb"]
    mine = f.api("GET", "/my/flags", ea, 200).json()
    assert len(mine) == 1 and mine[0]["attempt_id"] == world["att"][ea.id]
    n = mine[0]
    assert n["events"] == 1 and n["stage"] == "new" and n["outcome_text"] is None and n["auto_submitted"] is False
    assert not ({"severity", "notes", "evidence", "event_type"} & set(n))
    assert [x["attempt_id"] for x in f.api("GET", "/my/flags", eb, 200).json()] == [world["att"][eb.id]]
    iid = world["inc"][ea.id]
    f.api("POST", f"/security/incidents/{iid}/resolve", admin, 200, json={"status": "confirmed", "note": "seen"})
    assert f.api("GET", "/my/flags", ea, 200).json()[0]["outcome_text"] == "Reviewed — a policy issue was confirmed"
    f.api("POST", f"/security/incidents/{iid}/close", admin, 200)
    done = f.api("GET", "/my/flags", ea, 200).json()[0]
    assert done["stage"] == "resolved" and done["outcome_text"] == "Reviewed — a policy issue was confirmed"
