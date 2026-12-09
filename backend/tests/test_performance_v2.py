"""Monthly performance v2: recommended weights, N/A handling, previous-month comparison, development areas, the
approved monthly summary, recommended development plans and the performance dashboard default cycle."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.core import clock
from app.integrations.ai import review_summary
from app.models import DevelopmentPlan, PerformanceRatingWeights, WorkModule
from app.modules.performance.service import DEFAULT_WEIGHTS, LEGACY_DEFAULT_WEIGHTS, combine
from app.services.bootstrap import bootstrap


@pytest.fixture(autouse=True)
def _no_ai(monkeypatch):
    monkeypatch.setattr(review_summary, "ai_available", lambda: False)


@pytest.fixture()
def org(f, admin):
    clock.set_now(datetime(2026, 11, 20, 6, 0, tzinfo=timezone.utc))
    devops = f.api("POST", "/departments", admin, 201, json={"name": "DevOps"}).json()
    qa = f.api("POST", "/departments", admin, 201, json={"name": "Testing / QA"}).json()
    aws = f.api("POST", "/skills", admin, 201, json={"name": "AWS", "department_requirements": [
        {"department_id": devops["id"], "required_level": 3}]}).json()
    linux = f.api("POST", "/skills", admin, 201, json={"name": "Linux", "department_requirements": [
        {"department_id": devops["id"], "required_level": 4}]}).json()
    lead = f.user("lead@test.local", "Dept Head", roles=("team_lead", "department_head"), department_id=devops["id"])
    f.api("PUT", f"/departments/{devops['id']}", admin, 200, json={"name": "DevOps", "head_user_id": lead.id})
    emp = f.user("dev@test.local", "Dev Employee", department_id=devops["id"], manager_id=lead.id)
    tester = f.user("qa@test.local", "QA Employee", department_id=qa["id"])
    return dict(devops=devops, qa=qa, aws=aws, linux=linux, lead=lead, emp=emp, tester=tester)


def cycle(f, admin, org, month, scope="department"):
    body = {"name": f"Review {month}", "period_month": month, "scope": scope, "start_date": "2026-11-01",
            "end_date": "2026-12-10", "self_review_enabled": False}
    if scope == "department":
        body["department_id"] = org["devops"]["id"]
    c = f.api("POST", "/performance/cycles", admin, 201, json=body).json()
    revs = f.api("GET", f"/performance/cycles/{c['id']}/reviews", admin, 200).json()
    return c, {r["user_id"]: r["id"] for r in revs}


def goal(f, org, start, due, pct):
    g = f.api("POST", "/goals", org["lead"], 201, json={"title": f"Goal {due}", "user_id": org["emp"].id,
                                                         "start_date": start, "due_date": due}).json()
    f.api("POST", f"/goals/{g['id']}/verify", org["lead"], 200, json={"achievement_pct": pct})


def approve_and_publish(f, lead, rid):
    m = f.api("PUT", f"/performance/reviews/{rid}/manager", lead, 200, json={"feedback": "Steady month", "submit": True}).json()
    out = f.api("POST", f"/performance/reviews/{rid}/approve", lead, 200, json={"final_rating": m["calculated_rating"]}).json()
    f.api("POST", f"/performance/reviews/{rid}/publish", lead, 200)
    return out


# ---------------------------------------------------------------- weights

def test_recommended_default_weights_and_explicit_reset(f, admin, org, db):
    assert DEFAULT_WEIGHTS == {"assessments": 35, "skills": 25, "work": 25, "goals": 15, "learning": 0}
    rec = f.api("GET", "/performance/weights/recommended", admin, 200).json()
    assert rec["matches_recommended"] is True and rec["organization_default"] == DEFAULT_WEIGHTS
    # An existing installation keeps its stored default: bootstrap never overwrites it.
    f.api("PUT", "/performance/weights", admin, 200, json={"weights": LEGACY_DEFAULT_WEIGHTS})
    bootstrap(db)
    db.expire_all()
    stored = db.scalar(select(PerformanceRatingWeights).where(PerformanceRatingWeights.department_id.is_(None),
                                                              PerformanceRatingWeights.designation_id.is_(None)))
    assert stored.weights == LEGACY_DEFAULT_WEIGHTS
    assert f.api("GET", "/performance/weights/recommended", admin, 200).json()["matches_recommended"] is False
    f.api("POST", "/performance/weights/reset-defaults", org["emp"], 403)
    out = f.api("POST", "/performance/weights/reset-defaults", admin, 200).json()
    assert out["weights"] == DEFAULT_WEIGHTS


def test_department_override_is_used_by_reviews(f, admin, org):
    override = {"skills": 20, "work": 40, "goals": 20, "assessments": 20, "learning": 0}
    f.api("PUT", "/performance/weights", admin, 200, json={"department_id": org["devops"]["id"], "weights": override})
    _, revs = cycle(f, admin, org, "2026-11", scope="organization")
    dev = f.api("GET", f"/performance/reviews/{revs[org['emp'].id]}", admin, 200).json()
    qa = f.api("GET", f"/performance/reviews/{revs[org['tester'].id]}", admin, 200).json()
    assert dev["weights_used"] == override
    assert qa["weights_used"] == {k: float(v) for k, v in DEFAULT_WEIGHTS.items()} or qa["weights_used"] == DEFAULT_WEIGHTS


def test_na_components_are_excluded_and_zero_weight_learning_is_harmless():
    comps = {"skills": {"score": 60}, "work": {"score": None}, "goals": {"score": 90}, "assessments": {"score": None},
             "learning": {"score": 100}}
    out = combine(comps, DEFAULT_WEIGHTS)
    rows = {r["component"]: r for r in out["rows"]}
    assert rows["work"]["applicable"] is False and rows["work"]["contribution"] == 0
    assert rows["learning"]["effective_weight"] == 0  # enabled only when an organization gives it a weight
    assert out["score"] == round((60 * 25 + 90 * 15) / 40, 2)
    assert combine({c: {"score": None} for c in DEFAULT_WEIGHTS}, DEFAULT_WEIGHTS)["score"] is None


# ---------------------------------------------------------------- comparison, areas, summary

def test_previous_month_comparison_and_development_areas(f, admin, org):
    goal(f, org, "2026-10-01", "2026-10-28", 50)
    _, oct_revs = cycle(f, admin, org, "2026-10")
    approve_and_publish(f, org["lead"], oct_revs[org["emp"].id])
    goal(f, org, "2026-11-01", "2026-11-28", 80)
    _, nov_revs = cycle(f, admin, org, "2026-11")
    rid = nov_revs[org["emp"].id]
    r = f.api("GET", f"/performance/reviews/{rid}", org["lead"], 200).json()
    c = r["comparison"]
    assert c["previous_period"] == "2026-10" and c["consecutive"] is True
    assert c["overall"] == {"current": 80.0, "previous": 50.0, "change": 30.0, "improvement_pct": 60.0}
    goals = next(x for x in c["components"] if x["component"] == "goals")
    assert goals["improvement_pct"] == 60.0
    assert next(x for x in c["components"] if x["component"] == "work")["improvement_pct"] is None  # N/A both months
    areas = r["development_areas"]
    assert {a["label"] for a in areas if a["kind"] == "skill"} == {"AWS", "Linux"}
    assert not any(a["kind"] == "component" and a["component"] == "goals" for a in areas)  # 80 >= target
    # Before publication the employee sees neither scores nor the comparison.
    mine = f.api("GET", f"/performance/reviews/{rid}", org["emp"], 200).json()
    assert mine["comparison"] is None and mine["summary"] is None


def test_summary_draft_requires_manager_approval(f, admin, org):
    goal(f, org, "2026-11-01", "2026-11-28", 40)
    _, revs = cycle(f, admin, org, "2026-11")
    rid = revs[org["emp"].id]
    f.api("POST", f"/performance/reviews/{rid}/summary/draft", org["emp"], 403)
    d = f.api("POST", f"/performance/reviews/{rid}/summary/draft", org["lead"], 200).json()
    assert d["status"] == "draft" and d["source"] == "template" and "Dev Employee" in d["draft"]
    assert "Areas requiring development" in d["draft"] and "rating" not in d["draft"].lower()
    out = approve_and_publish(f, org["lead"], rid)
    mine = f.api("GET", f"/performance/reviews/{rid}", org["emp"], 200).json()
    assert mine["summary"] is None  # a draft is never shown to the employee
    rating = mine["final_rating"]
    edited = d["draft"] + "\n\nGreat attitude in incident reviews."
    s = f.api("PUT", f"/performance/reviews/{rid}/summary", org["lead"], 200, json={"text": edited, "approve": True}).json()
    assert s["status"] == "approved" and s["approved_by"] == "Dept Head"
    mine = f.api("GET", f"/performance/reviews/{rid}", org["emp"], 200).json()
    assert mine["summary"]["text"] == edited and mine["final_rating"] == rating == out["final_rating"]
    f.api("PUT", f"/performance/reviews/{rid}/summary", org["lead"], 409, json={"text": "rewrite", "approve": True})
    f.api("POST", f"/performance/reviews/{rid}/summary/draft", org["lead"], 409)


# ---------------------------------------------------------------- development plan recommendation

def test_recommended_development_plan_after_approval(f, admin, org, db):
    db.add(WorkModule(user_id=org["emp"].id, name="Linux administration", skill_id=org["linux"]["id"], status="active"))
    db.commit()
    goal(f, org, "2026-11-01", "2026-11-28", 30)
    _, revs = cycle(f, admin, org, "2026-11")
    rid = revs[org["emp"].id]
    m = f.api("PUT", f"/performance/reviews/{rid}/manager", org["lead"], 200, json={"feedback": "x", "submit": True}).json()
    out = f.api("POST", f"/performance/reviews/{rid}/approve", org["lead"], 200, json={"final_rating": m["calculated_rating"]}).json()
    assert out["development_plan"]["status"] == "recommended"
    pid = out["development_plan"]["id"]
    plan = next(p for p in f.api("GET", "/development/plans?status=recommended", org["lead"], 200).json() if p["id"] == pid)
    assert plan["source"] == "review_recommendation" and plan["review_id"] == rid and plan["target_date"]
    by_skill = {a["skill"]: a for a in plan["activities"] if a["skill"]}
    assert by_skill["Linux"]["module"] == "Linux administration" and by_skill["Linux"]["target_level"] == 4
    assert by_skill["AWS"]["target_level"] == 3 and by_skill["AWS"]["reassessment_date"]
    assert all(a["milestones"] for a in plan["activities"])
    assert any(a["skill"] is None and "Goals" in a["title"] for a in plan["activities"])  # goals 30 < target
    assert f.api("GET", "/my/development", org["emp"], 200).json() == []  # hidden until approved
    dash = f.api("GET", "/dashboard/reviewer", org["lead"], 200).json()
    assert [p["id"] for p in dash["plans_awaiting_approval"]] == [pid]
    # Publishing does not create a second plan.
    f.api("POST", f"/performance/reviews/{rid}/publish", org["lead"], 200)
    assert len(list(db.scalars(select(DevelopmentPlan).where(DevelopmentPlan.review_id == rid)))) == 1
    f.api("POST", f"/development/plans/{pid}/approve", org["emp"], 403)
    f.api("POST", f"/development/plans/{pid}/approve", org["lead"], 200)
    f.api("POST", f"/development/plans/{pid}/approve", org["lead"], 409)
    mine = f.api("GET", "/my/development", org["emp"], 200).json()
    assert [p["id"] for p in mine] == [pid] and mine[0]["status"] == "active"
    detail = f.api("GET", f"/performance/reviews/{rid}", org["emp"], 200).json()
    assert detail["development_plan"]["id"] == pid


def test_no_plan_when_nothing_below_target(f, admin, org, db):
    f.api("PUT", f"/employees/{org['emp'].id}", admin, 200, json={"department_id": org["qa"]["id"]})  # no requirements
    goal(f, org, "2026-11-01", "2026-11-28", 95)
    _, revs = cycle(f, admin, org, "2026-11", scope="organization")
    rid = revs[org["emp"].id]
    m = f.api("PUT", f"/performance/reviews/{rid}/manager", admin, 200, json={"feedback": "x", "submit": True}).json()
    out = f.api("POST", f"/performance/reviews/{rid}/approve", admin, 200, json={"final_rating": m["calculated_rating"]}).json()
    assert out["development_plan"] is None


# ---------------------------------------------------------------- dashboard default

def test_performance_dashboard_defaults_to_latest_cycle_with_ratings(f, admin, org):
    goal(f, org, "2026-10-01", "2026-10-28", 70)
    oct_cycle, oct_revs = cycle(f, admin, org, "2026-10")
    approve_and_publish(f, org["lead"], oct_revs[org["emp"].id])
    nov_cycle, _ = cycle(f, admin, org, "2026-11")
    d = f.api("GET", "/dashboard/performance", admin, 200).json()
    assert d["cycle_id"] == oct_cycle["id"] and d["default_reason"] == "latest_with_ratings"
    assert sum(x["count"] for x in d["rating_distribution"]) == 1
    explicit = f.api("GET", f"/dashboard/performance?cycle_id={nov_cycle['id']}", admin, 200).json()
    assert explicit["cycle_id"] == nov_cycle["id"] and explicit["default_reason"] is None


# ---------------------------------------------------------------- S-011 custom role scope

def test_cycles_list_respects_scope_for_custom_roles(f, admin, org, db):
    """S-011: a custom (non-built-in, not organization-wide) role holding performance.review sees only cycles that
    contain reviews of its own people, with status counts from those reviews only — never organization-wide totals."""
    from app.models import Permission, Role, RolePermission, UserRole
    role = Role(code="qa_coach", name="QA coach", description="custom", is_system=False)
    db.add(role)
    db.flush()
    db.add(RolePermission(role_id=role.id, permission_id=db.scalar(select(Permission.id).where(Permission.code == "performance.review"))))
    db.commit()
    coach = f.user("coach@test.local", "QA Coach", department_id=org["qa"]["id"])
    db.add(UserRole(user_id=coach.id, role_id=role.id))
    db.commit()

    org_cycle, org_revs = cycle(f, admin, org, "2026-11", scope="organization")   # everyone, incl. DevOps people
    dept_cycle, _ = cycle(f, admin, org, "2026-10")                              # DevOps only
    all_cycles = {c["id"]: c for c in f.api("GET", "/performance/cycles", admin, 200).json()}
    assert sum(all_cycles[org_cycle["id"]]["status_counts"].values()) == len(org_revs)

    seen = {c["id"]: c for c in f.api("GET", "/performance/cycles", coach, 200).json()}
    # Nobody reports to the coach yet: no cycle (and no organization-wide count) is visible.
    assert seen == {}
    assert f.api("GET", f"/performance/cycles/{org_cycle['id']}/reviews", coach, 200).json() == []

    # Once the QA tester reports to the coach, only the organization cycle appears, counting that one review.
    f.api("PUT", f"/employees/{org['tester'].id}", admin, 200, json={"manager_id": coach.id})
    seen = {c["id"]: c for c in f.api("GET", "/performance/cycles", coach, 200).json()}
    assert set(seen) == {org_cycle["id"]} and dept_cycle["id"] not in seen
    assert sum(seen[org_cycle["id"]]["status_counts"].values()) == 1
    rows = f.api("GET", f"/performance/cycles/{org_cycle['id']}/reviews", coach, 200).json()
    assert [r["user_id"] for r in rows] == [org["tester"].id]
