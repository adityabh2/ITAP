"""Adding skills straight to a department or a designation.

Several skills are added in one request (existing ones by id, new ones by name), they are still there when the
department is read again, one mapping can be edited or removed without touching the others, and removing a mapping
never deletes the skill from the catalogue. Designation requirements take precedence over department ones."""
import pytest
from sqlalchemy import func, select

from app.models import Department, DepartmentCompetency, Designation, Organization, Skill


@pytest.fixture()
def devops(f, admin, db):
    org_id = db.scalar(select(Organization.id))
    dept = Department(organization_id=org_id, name="DevOps")
    desig = Designation(organization_id=org_id, name="DevOps Engineer")
    aws, linux = Skill(name="AWS"), Skill(name="Linux")
    db.add_all([dept, desig, aws, linux])
    db.commit()
    return {"dept": dept, "desig": desig, "aws": aws, "linux": linux}


def _names(f, admin, dept_id):
    return {c["skill"]: (c["required_level"], c["weight"]) for c in f.api("GET", f"/departments/{dept_id}", admin, 200).json()["competencies"]}


def test_several_skills_are_added_at_once_and_are_still_there_when_read_again(f, admin, db, devops):
    d = devops["dept"].id
    out = f.api("POST", f"/departments/{d}/skills", admin, 200, json={
        "skills": [{"skill_id": devops["aws"].id}, {"skill_id": devops["linux"].id}, {"name": "Docker"}, {"name": " kubernetes "}],
        "required_level": 4, "weight": 2}).json()
    assert out["added"] == 4 and sorted(out["created"]) == ["Docker", "kubernetes"]
    assert _names(f, admin, d) == {"AWS": (4, 2.0), "Linux": (4, 2.0), "Docker": (4, 2.0), "kubernetes": (4, 2.0)}
    # Sending the same request again adds nothing and creates no second "Docker".
    again = f.api("POST", f"/departments/{d}/skills", admin, 200, json={"skills": [{"skill_id": devops["aws"].id}, {"name": "docker"}]}).json()
    assert again["added"] == 0 and again["created"] == [] and again["already"] == 2
    assert db.scalar(select(func.count()).select_from(Skill).where(func.lower(Skill.name) == "docker")) == 1
    assert db.scalar(select(func.count()).select_from(DepartmentCompetency).where(DepartmentCompetency.department_id == d)) == 4


def test_one_mapping_is_edited_or_removed_and_the_skill_stays_in_the_catalogue(f, admin, db, devops):
    d, aws, linux = devops["dept"].id, devops["aws"].id, devops["linux"].id
    f.api("POST", f"/departments/{d}/skills", admin, 200, json={"skills": [{"skill_id": aws}, {"skill_id": linux}]})
    f.api("PATCH", f"/departments/{d}/skills/{aws}", admin, 200, json={"required_level": 5, "weight": 3})
    assert _names(f, admin, d) == {"AWS": (5, 3.0), "Linux": (3, 1.0)}
    f.api("DELETE", f"/departments/{d}/skills/{linux}", admin, 200)
    assert _names(f, admin, d) == {"AWS": (5, 3.0)}
    assert db.get(Skill, linux) is not None and db.get(Skill, linux).is_active
    f.api("DELETE", f"/departments/{d}/skills/{linux}", admin, 404)   # already removed
    f.api("PATCH", f"/departments/{d}/skills/{linux}", admin, 404, json={"required_level": 2})


def test_bad_requests_are_refused_with_a_reason(f, admin, db, devops):
    d, aws = devops["dept"].id, devops["aws"].id
    f.api("POST", "/departments/99999/skills", admin, 404, json={"skills": [{"skill_id": aws}]})
    f.api("POST", f"/departments/{d}/skills", admin, 404, json={"skills": [{"skill_id": 99999}]})
    f.api("POST", f"/departments/{d}/skills", admin, 422, json={"skills": []})
    f.api("POST", f"/departments/{d}/skills", admin, 422, json={"skills": [{}]})
    off = Skill(name="Retired tool", is_active=False)
    db.add(off)
    db.commit()
    r = f.api("POST", f"/departments/{d}/skills", admin, 422, json={"skills": [{"skill_id": off.id}]}).json()
    assert "inactive" in r["detail"].lower()
    # The whole-list save no longer fails with a server error when a skill is listed twice.
    f.api("PUT", f"/departments/{d}/competencies", admin, 422, json=[{"skill_id": aws, "required_level": 3}, {"skill_id": aws, "required_level": 4}])
    emp = f.user("plain@test.local")
    f.api("POST", f"/departments/{d}/skills", emp, 403, json={"skills": [{"skill_id": aws}]})
    assert _names(f, admin, d) == {}


def test_designation_skills_work_the_same_way_and_take_precedence(f, admin, db, devops):
    d, g, aws, linux = devops["dept"].id, devops["desig"].id, devops["aws"].id, devops["linux"].id
    f.api("POST", f"/departments/{d}/skills", admin, 200, json={"skills": [{"skill_id": aws}, {"skill_id": linux}], "required_level": 2})
    out = f.api("POST", f"/designations/{g}/skills", admin, 200, json={"skills": [{"skill_id": aws}, {"name": "Terraform"}], "required_level": 5}).json()
    assert out["added"] == 2 and out["created"] == ["Terraform"]
    emp = f.user("eng@test.local", department_id=d, designation_id=g)
    required = {r["skill"]: r["required_level"] for r in f.api("GET", f"/employees/{emp.id}/skills", admin, 200).json() if r["required_level"]}
    assert required == {"AWS": 5, "Linux": 2, "Terraform": 5}   # designation wins for AWS; department gives Linux
    f.api("PATCH", f"/designations/{g}/skills/{aws}", admin, 200, json={"required_level": 4})
    f.api("DELETE", f"/designations/{g}/skills/{aws}", admin, 200)
    required = {r["skill"]: r["required_level"] for r in f.api("GET", f"/employees/{emp.id}/skills", admin, 200).json() if r["required_level"]}
    assert required == {"AWS": 2, "Linux": 2, "Terraform": 5}   # back to the department's requirement
