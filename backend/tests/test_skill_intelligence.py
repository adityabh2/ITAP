"""Employee skill intelligence from real records: configurable target / difficulty / module mapping, level history,
previous level and improvement, assessment dates and reassessment, strongest / weakest skills, evidence (paged) and
learning recommended for gaps from modules mapped to the skill."""
from sqlalchemy import select

from app.core import clock
from app.models import Department, Organization, SkillEvidence
from app.modules.skills.service import set_rating

from .conftest import ist


def _setup(f, admin, db):
    clock.set_now(ist(2026, 12, 1, 10))
    org_id = db.scalar(select(Organization.id))
    dept = Department(organization_id=org_id, name="Billing")
    db.add(dept)
    db.commit()
    emp = f.user("eva@test.local", "Eva Employee", department_id=dept.id)
    refunds = f.api("POST", "/skills", admin, 201, json={
        "name": "Refunds", "target_proficiency": 4, "difficulty": "hard", "reassessment_days": 30,
        "default_required_level": 3}).json()
    ledgers = f.api("POST", "/skills", admin, 201, json={"name": "Ledgers", "target_proficiency": 2}).json()
    f.api("PUT", f"/departments/{dept.id}/competencies", admin, 200,
          json=[{"skill_id": refunds["id"], "required_level": 4}, {"skill_id": ledgers["id"], "required_level": 2}])
    return emp, refunds, ledgers, dept


def test_skill_configuration_round_trips(f, admin, db):
    _, refunds, _, dept = _setup(f, admin, db)
    assert (refunds["target_proficiency"], refunds["difficulty"], refunds["reassessment_days"]) == (4, "hard", 30)
    m = f.api("POST", "/modules", admin, 201, json={"name": "Refund basics", "topics": ["Rules"],
                                                     "skill_ids": [refunds["id"]], "user_id": admin.id}).json()
    listed = f.api("GET", f"/skills?page=1&module_id={m['id']}", admin, 200).json()
    assert [s["name"] for s in listed["items"]] == ["Refunds"]
    assert listed["items"][0]["modules"] == [{"id": m["id"], "name": "Refund basics"}]
    assert f.api("GET", f"/skills?page=1&department_id={dept.id}&sort=name", admin, 200).json()["total"] == 2


def test_profile_history_gap_improvement_and_recommendations(f, admin, db):
    emp, refunds, ledgers, _ = _setup(f, admin, db)
    module = f.api("POST", "/modules", admin, 201, json={"name": "Refund mastery", "topics": ["Escalations"],
                                                          "skill_ids": [refunds["id"]], "user_id": admin.id}).json()
    # History: two official changes and assessment results on different days.
    clock.set_now(ist(2026, 10, 1, 10))
    set_rating(db, admin.id, emp.id, refunds["id"], "official", 1, "baseline")
    db.add(SkillEvidence(user_id=emp.id, skill_id=refunds["id"], source_type="assessment", score=35.0, at=clock.now()))
    clock.set_now(ist(2026, 11, 15, 10))
    set_rating(db, admin.id, emp.id, refunds["id"], "official", 2, "improved")
    db.add(SkillEvidence(user_id=emp.id, skill_id=refunds["id"], source_type="assessment", score=55.0, at=clock.now()))
    set_rating(db, admin.id, emp.id, ledgers["id"], "official", 3, "strong")
    db.commit()
    clock.set_now(ist(2026, 12, 20, 10))

    rows = {r["skill"]: r for r in f.api("GET", f"/employees/{emp.id}/skills", admin, 200).json()}
    r = rows["Refunds"]
    assert (r["current_level"], r["required_level"], r["gap"], r["previous_level"]) == (2, 4, 2, 1)
    assert r["improvement_pct"] == 100.0
    assert r["last_assessment_date"].startswith("2026-11-15")
    assert r["next_reassessment_date"] == "2026-12-15" and r["reassessment_due"] is True
    assert r["assessment_evidence_count"] == 2 and r["assessment_average"] == 45.0
    assert [m["module_id"] for m in r["recommended_modules"]] == [module["id"]]
    assert rows["Ledgers"]["gap"] == 0 and rows["Ledgers"]["recommended_modules"] == []

    # The employee sees the same on their own profile; another employee cannot.
    own = {r["skill"]: r for r in f.api("GET", f"/employees/{emp.id}/skills", emp, 200).json()}
    assert own["Refunds"]["improvement_pct"] == 100.0 and own["Refunds"]["recommended_modules"]
    other = f.user("oscar@test.local")
    f.api("GET", f"/employees/{emp.id}/skills", other, 403)
    f.api("GET", f"/employees/{emp.id}/skills/history", other, 403)

    hist = f.api("GET", f"/employees/{emp.id}/skills/history", emp, 200).json()
    series = {s["skill"]: s for s in hist["skills"]}["Refunds"]
    kinds = [(p["kind"], p["level"] or p["score"]) for p in series["points"]]
    assert kinds == [("official", 1), ("assessment", 35.0), ("official", 2), ("assessment", 55.0)]
    assert hist["strongest"][0]["skill"] == "Ledgers" and hist["weakest"][0]["skill"] == "Refunds"

    # Evidence is paged and filterable.
    ev = f.api("GET", f"/employees/{emp.id}/skills/{refunds['id']}/evidence?page=1&page_size=1&source_type=assessment",
               emp, 200).json()
    assert ev["evidence_total"] == 2 and len(ev["evidence"]) == 1 and ev["evidence"][0]["score"] == 55.0
    assert len(ev["history"]) == 2
    # Completing learning never changes the official level by itself.
    f.api("POST", f"/modules/{module['id']}/assignments", admin, 201, json={"target_type": "user", "target_ids": [emp.id]})
    from app.modules.learning_modules.processing import process_queue
    doc = f.api("POST", f"/modules/{module['id']}/materials", admin, 201,
                files={"file": ("refunds.txt", b"Refunds are issued within thirty days.", "text/plain")}).json()
    process_queue(db)
    f.api("POST", f"/my/learning/{module['id']}/sections/reached", emp, 200, json={"material_id": doc["id"], "index": 0})
    f.api("PUT", f"/my/learning/{module['id']}/progress", emp, 200, json={"status": "completed"})
    assert {r["skill"]: r for r in f.api("GET", f"/employees/{emp.id}/skills", emp, 200).json()}["Refunds"]["current_level"] == 2
    # A completed module is no longer recommended.
    assert {r["skill"]: r for r in f.api("GET", f"/employees/{emp.id}/skills", emp, 200).json()}["Refunds"][
        "recommended_modules"] == []
