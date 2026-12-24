"""First sign-in: an employee tells TALVO their department, designation and what they work on before the portal opens.

The sign-in answer says whether that is still needed. Administrators are never held up. A department or designation
an administrator already set cannot be changed by the employee here."""
import pytest
from sqlalchemy import select

from app.models import (Department, DepartmentCompetency, Designation, DesignationCompetency, EmployeeProfile, Organization,
                        Skill)


@pytest.fixture()
def places(db):
    org_id = db.scalar(select(Organization.id))
    devops, support = Department(organization_id=org_id, name="DevOps"), Department(organization_id=org_id, name="Support")
    eng, sup = Designation(organization_id=org_id, name="DevOps Engineer"), Designation(organization_id=org_id, name="Support Engineer")
    db.add_all([devops, support, eng, sup])
    db.commit()
    return {"devops": devops, "support": support, "eng": eng, "sup": sup}


def _needed(f, user):
    return f.api("GET", "/auth/me", user, 200).json()["onboarding_required"]


def test_a_new_employee_must_complete_their_profile_once(f, admin, db, places):
    emp = f.user("fresh@test.local")
    assert _needed(f, emp) is True
    start = f.api("GET", "/me/onboarding", emp, 200).json()
    assert start["required"] is True and start["missing"] == ["department", "designation", "topics"]
    assert {d["name"] for d in start["departments"]} >= {"DevOps", "Support"}
    assert {d["name"] for d in start["designations"]} >= {"DevOps Engineer", "Support Engineer"}
    # Every part is needed.
    f.api("POST", "/me/onboarding", emp, 422, json={"department_id": places["devops"].id, "designation_id": places["eng"].id, "topics": []})
    f.api("POST", "/me/onboarding", emp, 422, json={"department_id": places["devops"].id, "topics": ["Linux"]})
    f.api("POST", "/me/onboarding", emp, 422, json={"designation_id": places["eng"].id, "topics": ["Linux"]})
    assert _needed(f, emp) is True
    out = f.api("POST", "/me/onboarding", emp, 200, json={
        "department_id": places["devops"].id, "designation_id": places["eng"].id, "topics": ["Linux", "Docker"]}).json()
    assert out["required"] is False and out["missing"] == []
    me = f.api("GET", "/auth/me", emp, 200).json()
    assert (me["department"], me["designation"], me["onboarding_required"]) == ("DevOps", "DevOps Engineer", False)
    assert [t["name"] for t in f.api("GET", "/me/expertise", emp, 200).json()["topics"]] == ["Docker", "Linux"]


def test_what_an_administrator_already_set_is_kept(f, admin, db, places):
    emp = f.user("placed@test.local", department_id=places["support"].id, designation_id=places["sup"].id)
    start = f.api("GET", "/me/onboarding", emp, 200).json()
    assert start["missing"] == ["topics"] and start["department_id"] == places["support"].id
    # Trying to move themselves to another department changes nothing; only the missing part is saved.
    f.api("POST", "/me/onboarding", emp, 200, json={"department_id": places["devops"].id, "designation_id": places["eng"].id,
                                                    "topics": ["Windows"]})
    db.expire_all()
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == emp.id))
    assert (prof.department_id, prof.designation_id) == (places["support"].id, places["sup"].id)
    assert _needed(f, emp) is False


def test_administrators_are_not_held_up(f, admin, places):
    assert _needed(f, admin) is False
    assert f.api("GET", "/me/onboarding", admin, 200).json()["required"] is False


def test_the_profile_becomes_incomplete_again_when_every_topic_is_removed(f, admin, places):
    emp = f.user("again@test.local", department_id=places["devops"].id, designation_id=places["eng"].id)
    f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["AWS"]})
    assert _needed(f, emp) is False
    f.api("PUT", "/me/expertise", emp, 200, json={"topics": []})
    assert _needed(f, emp) is True


def test_the_picker_offers_the_skill_catalogue(f, admin, db):
    """Before anyone has listed a topic: the department's and designation's required skills first, then the catalogue."""
    org = db.scalar(select(Organization.id))
    dep, des = Department(organization_id=org, name="Cloud"), Designation(organization_id=org, name="Cloud Engineer")
    aws, docker, off = Skill(name="AWS"), Skill(name="Docker"), Skill(name="Old tool", is_active=False)
    db.add_all([dep, des, aws, docker, off])
    db.commit()
    db.add_all([DepartmentCompetency(department_id=dep.id, skill_id=aws.id, required_level=3),
                DesignationCompetency(designation_id=des.id, skill_id=docker.id, required_level=3)])
    db.commit()
    who = f.user("c@test.local", department_id=dep.id, designation_id=des.id)

    def names(path="/expertise/suggestions"):
        r = f.api("GET", path, who, 200).json()
        return {k: [t["name"] for t in r[k]] for k in ("popular", "department", "results")} | {"exact": r["exact"]}
    first = names()
    assert first["department"] == ["AWS", "Docker"] and "Docker" in first["popular"] and "Old tool" not in first["popular"]
    assert names("/expertise/suggestions?q=dock") == {**first, "results": ["Docker"], "exact": False}
    assert names("/expertise/suggestions?q=docker")["exact"] is True
    f.api("PUT", "/me/expertise", who, 200, json={"topics": ["docker"]})
    assert names("/expertise/suggestions?q=docker")["results"] == ["Docker"]  # listed once, in the spelling of the catalogue
