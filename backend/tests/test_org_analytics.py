"""Organisation analytics for the admin dashboard: real numbers, every filter, scope (plan 2026-12-07 dashboards,
Task 4)."""
from app.models import Assessment

from .test_learning import _module, org  # noqa: F401  (fixture)
from .test_modules_workflow import _assign


def _exam(f, admin, org, people, name="Weekly check"):  # noqa: F811
    qa = f.question(admin, f"{name} refund?", ["right", "wrong"], [0], skill_id=org.skill.id)
    qb = f.question(admin, f"{name} ledger?", ["right", "wrong"], [0], skill_id=org.other_skill.id)
    a = f.assessment(admin, [qa["id"], qb["id"]], [u.id for u in people], max_attempts=1, pass_percentage=50)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 120)
    return a, inst


def _sit(f, user, inst, refund: str, ledger: str):
    st = f.api("POST", f"/exams/{inst['id']}/start", user, 200).json()
    hdr = {"X-Exam-Session": st["session_token"]}
    for q in st["questions"]:
        pick = refund if "refund" in q["title"] else ledger
        opt = next(o for o in q["options"] if o["text"] == pick)
        f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", user, 200, headers=hdr,
              json={"attempt_question_id": q["id"], "selected_option_ids": [opt["id"]]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", user, 200, headers=hdr)
    return st["attempt"]["id"]


def _three(f, admin, org):  # noqa: F811
    a, inst = _exam(f, admin, org, [org.priya, org.raj, org.omar])
    _sit(f, org.priya, inst, "right", "right")   # 100
    _sit(f, org.raj, inst, "right", "wrong")     # 50
    _sit(f, org.omar, inst, "wrong", "wrong")    # 0
    return a


def _an(f, user, qs="", expect=200):
    return f.api("GET", f"/dashboard/analytics?start=2026-12-01&end=2026-12-31{qs}", user, expect).json()


def test_analytics_numbers_match_records(f, admin, db, org):  # noqa: F811
    _three(f, admin, org)
    out = _an(f, admin)
    k = out["kpis"]
    assert k["completed"] == 3 and k["average_percent"] == 50.0 and k["scheduled"] == 1
    assert out["pass_fail"] == {"passed": 2, "failed": 1}
    depts = {d["name"]: d for d in out["departments"]}
    assert depts["Billing"]["average_percent"] == 75.0 and depts["Billing"]["attempts"] == 2
    assert depts["Platform"]["average_percent"] == 0.0 and depts["Platform"]["pass_rate"] == 0.0
    assert out["trend"] == [{"month": "2026-12", "average_percent": 50.0, "pass_percent": 66.7, "attempts": 3}]
    assert [e["name"] for e in out["employees"]["top"]][0] == "Priya Raman"
    assert out["employees"]["needs_improvement"][0]["name"] == "Omar Out"
    skills = {s["skill"]: s for s in out["skills"]}
    assert skills["Refund handling"]["average_percent"] == 66.7 and skills["Ledgers"]["average_percent"] == 33.3
    assert sum(h["count"] for h in out["heatmap"]) == 3 and out["target_percent"] == 50.0
    part = out["participation"]
    assert part[-1]["month"] == "2026-12" and part[-1]["invited"] == 3 and part[-1]["attempted"] == 3


def test_analytics_filters_change_every_series(f, admin, db, org):  # noqa: F811
    _three(f, admin, org)
    out = _an(f, admin, f"&department_id={org.billing.id}")
    assert out["kpis"]["completed"] == 2 and out["kpis"]["average_percent"] == 75.0
    assert [d["name"] for d in out["departments"]] == ["Billing"]
    assert {e["name"] for e in out["employees"]["top"]} | {e["name"] for e in out["employees"]["needs_improvement"]} \
        == {"Priya Raman", "Raj Kumar"}
    assert out["trend"][0]["attempts"] == 2
    one = _an(f, admin, f"&user_id={org.omar.id}")
    assert one["kpis"]["average_percent"] == 0.0 and one["pass_fail"] == {"passed": 0, "failed": 1}
    desig = _an(f, admin, f"&designation_id={org.analyst.id}")  # Priya and Omar
    assert desig["kpis"]["completed"] == 2 and desig["kpis"]["average_percent"] == 50.0
    early = f.api("GET", "/dashboard/analytics?start=2026-11-01&end=2026-11-30", admin, 200).json()
    assert early["kpis"]["completed"] == 0 and early["trend"] == []


def test_analytics_scope_for_department_head(f, admin, db, org):  # noqa: F811
    _three(f, admin, org)
    out = _an(f, org.lead)
    assert out["scope"] == "team" and out["kpis"]["completed"] == 2 and out["kpis"]["departments"] == 1
    _an(f, org.lead, f"&user_id={org.omar.id}", expect=403)
    _an(f, org.priya, expect=403)


def test_analytics_empty_is_empty(f, admin):
    out = _an(f, admin)
    assert out["trend"] == [] and out["departments"] == [] and out["skills"] == [] and out["heatmap"] == []
    assert out["kpis"]["average_percent"] is None and out["pass_fail"] == {"passed": 0, "failed": 0}
    assert out["employees"] == {"top": [], "needs_improvement": []}


def test_analytics_module_filter(f, admin, db, org):  # noqa: F811
    a = _three(f, admin, org)
    m = _module(f, admin, admin, name="Refunds module")
    _assign(f, admin, m["id"], "user", [org.priya.id])
    b, inst2 = _exam(f, admin, org, [org.priya], name="Module exam")
    row = db.get(Assessment, b["id"])
    row.settings = {**(row.settings or {}), "module_ids": [m["id"]]}
    db.commit()
    _sit(f, org.priya, inst2, "right", "wrong")
    out = _an(f, admin, f"&module_id={m['id']}")
    assert out["kpis"]["completed"] == 1 and out["kpis"]["average_percent"] == 50.0
    mods = {x["name"]: x for x in out["modules"]}
    # Passing the module's exam completes the module (module outcomes rule H).
    assert mods["Refunds module"]["assigned"] == 1 and mods["Refunds module"]["completed"] == 1
    assert _an(f, admin, f"&assessment_id={a['id']}")["kpis"]["completed"] == 3


def test_analytics_scope_follows_the_permission_the_caller_holds(f, admin, db, org):  # noqa: F811
    """Final review #1: a Performance Reviewer (org-wide employees.view, no reports.view) sees the organisation."""
    _three(f, admin, org)
    pr = f.user("pr@test.local", "Pat Reviewer", roles=("performance_reviewer",))
    out = _an(f, pr)
    assert out["scope"] == "organization" and out["kpis"]["completed"] == 3


def test_analytics_target_is_never_null(f, admin):
    """Final review #8: with no results in range the target still has a value (the default pass mark)."""
    assert _an(f, admin)["target_percent"] == 70.0


def test_employee_count_leaves_out_people_who_have_left(f, admin, db):
    """Reported from the live site: with one working person the dashboard said "Employees 3". Deactivated, rejected
    and deleted accounts are not current employees; an invited person who has not signed in yet still is."""
    base = f.api("GET", "/dashboard/analytics", admin, 200).json()["kpis"]
    tile = f.api("GET", "/performance-centre/summary", admin, 200).json()["kpis"]  # the tiles on the dashboard
    left, no, gone = f.user("left@test.local", "Lee Left"), f.user("no@test.local", "Nora No"), f.user("gone@test.local", "Gina Gone")
    invited = f.api("POST", "/employees", admin, 201, json={"full_name": "Ivy Invited", "email": "ivy@test.local"}).json()
    f.api("POST", f"/employees/{left.id}/deactivate", admin, 200)
    no.status = "rejected"
    db.commit()
    f.api("DELETE", f"/employees/{gone.id}", admin, 200, json={"confirm_name": "Gina Gone"})
    k = f.api("GET", "/dashboard/analytics", admin, 200).json()["kpis"]
    assert invited["status"] == "invited"
    assert k["employees"] == base["employees"] + 1          # only the invited person was added
    assert k["active_employees"] == base["active_employees"]  # and she is not active yet
    t = f.api("GET", "/performance-centre/summary", admin, 200).json()["kpis"]
    assert (t["employees"], t["active_employees"]) == (tile["employees"] + 1, tile["active_employees"])
