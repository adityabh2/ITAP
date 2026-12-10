"""How many SQL statements each dashboard endpoint runs, and whether that number grows with the number of people.

A dashboard that runs a fixed number of statements stays fast as the organisation grows; one that runs a few more for
every person does not. Each endpoint is measured with a small organisation and again after more people have sat the
same examination, and may not run more statements the second time (within a small allowance) or exceed its budget.
Set DASHBOARD_QUERY_REPORT=1 to print the measured numbers.
"""
import os
import time

import pytest
from sqlalchemy import event

from .test_learning import org  # noqa: F401  (fixture)
from .test_org_analytics import _exam, _sit

ADMIN = ["/dashboard/overview", "/dashboard/analytics?start=2026-12-01&end=2026-12-31",
         "/dashboard/activity?page_size=6", "/performance-centre/summary", "/dashboard/home?start=2026-12-01&end=2026-12-31"]
MINE = ["/my/performance/summary", "/my/performance/marks", "/my/performance/skills", "/my/performance/monthly?months=6",
        "/my/flags", "/my/activity?page=1&page_size=8", "/dashboard/me/progress", "/my/assessments"]
# The most statements an endpoint may run, whatever the size of the organisation.
BUDGET = {"/dashboard/home?start=2026-12-01&end=2026-12-31": 90, "/dashboard/overview": 40, "/my/assessments": 10}
GROWTH = 3  # statements an endpoint may add when the organisation grows (new rows can touch a new lookup once)


def _measure(f, engine, user, path):
    n = [0]
    count = lambda *a, **k: n.__setitem__(0, n[0] + 1)  # noqa: E731
    f.headers(user)  # sign in outside the measurement
    event.listen(engine, "before_cursor_execute", count)
    t = time.perf_counter()
    try:
        r = f.client.get(f"/api{path}", headers=f.headers(user))
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert r.status_code == 200, (path, r.status_code, r.text[:200])
    return n[0], round((time.perf_counter() - t) * 1000)


@pytest.mark.parametrize("extra", [9])
def test_dashboard_statements_do_not_grow_with_people(f, admin, db, org, engine, extra):  # noqa: F811
    _, inst = _exam(f, admin, org, [org.priya, org.raj, org.omar])
    _sit(f, org.priya, inst, "right", "right")
    _sit(f, org.raj, inst, "right", "wrong")
    small = {p: _measure(f, engine, admin, p) for p in ADMIN} | {p: _measure(f, engine, org.priya, p) for p in MINE}

    more = [f.user(f"p{i}@test.local", f"Person {i:02d}", department_id=org.priya_dept_id if hasattr(org, "priya_dept_id") else None)
            for i in range(extra)]
    _, inst2 = _exam(f, admin, org, [org.priya, org.omar, *more], name="Second check")
    for i, u in enumerate([org.priya, org.omar, *more]):
        _sit(f, u, inst2, "right", "right" if i % 2 else "wrong")
    large = {p: _measure(f, engine, admin, p) for p in ADMIN} | {p: _measure(f, engine, org.priya, p) for p in MINE}

    if os.environ.get("DASHBOARD_QUERY_REPORT"):
        print("\nendpoint | statements small -> large | ms small -> large")
        for p in small:
            print(f"{p} | {small[p][0]} -> {large[p][0]} | {small[p][1]} -> {large[p][1]}")
    grew = {p: (small[p][0], large[p][0]) for p in small if large[p][0] > small[p][0] + GROWTH}
    assert not grew, f"statements grow with the number of people: {grew}"
    over = {p: large[p][0] for p, cap in BUDGET.items() if large[p][0] > cap}
    assert not over, f"over the statement budget: {over}"


def test_skill_gaps_for_many_people_match_the_per_person_matrix(f, admin, db, org, engine):  # noqa: F811
    """The dashboard reads everyone's skill gaps in a fixed number of statements; the answer must be exactly what the
    per-person skill matrix says (department, designation and individual requirements, current levels, inactive
    skills)."""
    from app.models import DepartmentCompetency, DesignationCompetency, EmployeeSkillProfile, Skill
    from app.modules.skills.service import skill_gaps_for, skill_matrix
    retired = Skill(name="Retired skill", is_active=False)
    db.add(retired)
    db.flush()
    db.add_all([
        DepartmentCompetency(department_id=org.billing.id, skill_id=org.other_skill.id, required_level=2),
        DepartmentCompetency(department_id=org.billing.id, skill_id=retired.id, required_level=5),
        DesignationCompetency(designation_id=org.analyst.id, skill_id=org.skill.id, required_level=5),
        EmployeeSkillProfile(user_id=org.raj.id, skill_id=org.skill.id, current_level=3),
        EmployeeSkillProfile(user_id=org.raj.id, skill_id=org.other_skill.id, current_level=4),
        EmployeeSkillProfile(user_id=org.omar.id, skill_id=org.other_skill.id, required_level_override=3, current_level=1),
    ])
    db.commit()
    people = [org.priya.id, org.raj.id, org.omar.id, admin.id]
    want = {u: [{k: r[k] for k in ("skill_id", "skill", "required_level", "gap")}
                for r in skill_matrix(db, u) if r["required_level"] and r["gap"] > 0] for u in people}
    assert any(want.values())
    n = [0]
    count = lambda *a, **k: n.__setitem__(0, n[0] + 1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", count)
    try:
        got = skill_gaps_for(db, people)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert {u: got.get(u, []) for u in people} == want
    assert n[0] <= 6


def test_the_combined_dashboard_request_returns_what_the_four_requests_return(f, admin, db, org):  # noqa: F811
    _, inst = _exam(f, admin, org, [org.priya, org.raj, org.omar])
    _sit(f, org.priya, inst, "right", "right")
    _sit(f, org.raj, inst, "right", "wrong")
    qs = "start=2026-12-01&end=2026-12-31"
    home = f.api("GET", f"/dashboard/home?{qs}", admin, 200).json()
    drop = lambda d: {k: v for k, v in d.items() if k != "generated_at"}  # noqa: E731
    assert drop(home["overview"]) == drop(f.api("GET", "/dashboard/overview", admin, 200).json())
    assert home["analytics"] == f.api("GET", f"/dashboard/analytics?{qs}", admin, 200).json()
    assert home["activity"] == f.api("GET", f"/dashboard/activity?page_size=6&{qs}", admin, 200).json()
    assert home["summary"] == f.api("GET", f"/performance-centre/summary?{qs}", admin, 200).json()
    assert home["summary"]["kpis"]["completed"] >= 2
    f.api("GET", "/dashboard/home", org.priya, 403)                       # an employee has no admin dashboard
    lead = f.api("GET", "/dashboard/home", org.lead, 200).json()          # a department head sees their team only
    assert lead["overview"]["scope"] == "team"
