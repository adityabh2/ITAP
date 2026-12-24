"""My Expertise: the technologies, tools and topics a person says they work with. Employees manage their own list in
a few seconds (no levels, no approval); administrators manage lists for people and departments and the organisation's
suggestions. A topic is a personal statement, never a verified skill: it assigns no examination and creates none."""
from sqlalchemy import func, select

from app.models import Assessment, AssessmentAssignment, Department, ExpertiseTopic, Organization, UserTopic


def _names(body) -> list[str]:
    return [t["name"] for t in body["topics"]]


def _dept(db, name):
    d = Department(organization_id=db.scalar(select(Organization.id)), name=name, code=name[:6].upper())
    db.add(d)
    db.commit()
    return d


def test_a_person_adds_and_removes_their_own_topics(f, admin):
    emp = f.user("emp@test.local", "Esha Emp")
    assert _names(f.api("GET", "/me/expertise", emp, 200).json()) == []
    out = f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["Linux", "AWS", "Docker"]}).json()
    assert _names(out) == ["AWS", "Docker", "Linux"]                       # alphabetical
    out = f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["AWS", "Python"]}).json()
    assert _names(out) == ["AWS", "Python"]                                # the list is replaced as a whole
    assert _names(f.api("GET", "/me/expertise", emp, 200).json()) == ["AWS", "Python"]


def test_the_same_topic_typed_differently_is_one_topic(f, admin, db):
    a, b = f.user("a@test.local", "Asha A"), f.user("b@test.local", "Bala B")
    f.api("PUT", "/me/expertise", a, 200, json={"topics": ["Kubernetes", "  kubernetes ", "KUBERNETES", "CI/CD"]})
    out = f.api("PUT", "/me/expertise", b, 200, json={"topics": ["kubernetes", "ci/cd", "Power   BI"]}).json()
    assert _names(out) == ["CI/CD", "Kubernetes", "Power BI"]              # the first spelling is kept; spaces tidied
    assert db.scalar(select(func.count()).select_from(ExpertiseTopic)) == 3


def test_bad_topic_lists_are_refused(f, admin):
    emp = f.user("emp@test.local", "Esha Emp")
    f.api("PUT", "/me/expertise", emp, 422, json={"topics": ["x" * 61]})
    f.api("PUT", "/me/expertise", emp, 422, json={"topics": [f"Topic {i}" for i in range(51)]})
    assert _names(f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["", "   ", "SQL"]}).json()) == ["SQL"]


def test_suggestions_show_popular_department_recent_and_search_results(f, admin, db):
    devops, support = _dept(db, "DevOps"), _dept(db, "IT Support")
    d1 = f.user("d1@test.local", "Dev One", department_id=devops.id)
    d2 = f.user("d2@test.local", "Dev Two", department_id=devops.id)
    s1 = f.user("s1@test.local", "Sup One", department_id=support.id)
    f.api("PUT", "/me/expertise", d1, 200, json={"topics": ["AWS", "Terraform", "Linux"]})
    f.api("PUT", "/me/expertise", s1, 200, json={"topics": ["Windows", "Linux", "Active Directory"]})
    out = f.api("GET", "/expertise/suggestions", d2, 200).json()
    assert out["popular"][0]["name"] == "Linux" and out["popular"][0]["people"] == 2
    assert {t["name"] for t in out["department"]} == {"AWS", "Terraform", "Linux"}      # what DevOps colleagues use
    assert "Windows" not in {t["name"] for t in out["department"]}
    assert out["recent"][0]["name"] in {"Windows", "Linux", "Active Directory"}        # the latest additions
    found = f.api("GET", "/expertise/suggestions?q=act", d2, 200).json()
    assert [t["name"] for t in found["results"]] == ["Active Directory"] and found["exact"] is False
    assert f.api("GET", "/expertise/suggestions?q=aws", d2, 200).json()["exact"] is True  # offer the match, not a copy


def test_an_administrator_manages_a_persons_topics_but_an_employee_cannot(f, admin):
    emp, other = f.user("emp@test.local", "Esha Emp"), f.user("o@test.local", "Omar Other")
    out = f.api("PUT", f"/employees/{emp.id}/expertise", admin, 200, json={"topics": ["Networking", "SQL"]}).json()
    assert _names(out) == ["Networking", "SQL"]
    assert _names(f.api("GET", f"/employees/{emp.id}/expertise", admin, 200).json()) == ["Networking", "SQL"]
    assert _names(f.api("GET", "/me/expertise", emp, 200).json()) == ["Networking", "SQL"]
    f.api("PUT", f"/employees/{emp.id}/expertise", other, 403, json={"topics": ["Hacking"]})
    f.api("GET", f"/employees/{emp.id}/expertise", other, 403)


def test_topics_are_added_to_many_people_or_a_whole_department_without_removing_any(f, admin, db):
    devops = _dept(db, "DevOps")
    a = f.user("a@test.local", "Asha A", department_id=devops.id)
    b = f.user("b@test.local", "Bala B", department_id=devops.id)
    c = f.user("c@test.local", "Chen C")
    f.api("PUT", "/me/expertise", a, 200, json={"topics": ["Python"]})
    out = f.api("POST", "/expertise/assign", admin, 200, json={"topics": ["AWS", "Linux"], "user_ids": [a.id, c.id]}).json()
    assert out == {"people": 2, "added": 4}
    assert _names(f.api("GET", "/me/expertise", a, 200).json()) == ["AWS", "Linux", "Python"]
    out = f.api("POST", "/expertise/assign", admin, 200, json={"topics": ["Linux", "CI/CD"], "department_id": devops.id}).json()
    assert out == {"people": 2, "added": 3}                                 # a already had Linux
    assert _names(f.api("GET", "/me/expertise", b, 200).json()) == ["CI/CD", "Linux"]
    assert _names(f.api("GET", "/me/expertise", c, 200).json()) == ["AWS", "Linux"]
    # a department's assigned topics are suggested to people who join it later
    new = f.user("n@test.local", "Nia New", department_id=devops.id)
    assert {"Linux", "CI/CD"} <= {t["name"] for t in f.api("GET", "/expertise/suggestions", new, 200).json()["department"]}
    f.api("POST", "/expertise/assign", a, 403, json={"topics": ["X"], "user_ids": [b.id]})
    f.api("POST", "/expertise/assign", admin, 400, json={"topics": ["X"]})   # nobody chosen


def test_administrators_manage_the_organisations_suggestions(f, admin):
    emp = f.user("emp@test.local", "Esha Emp")
    f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["AWS", "Rude Word"]})
    made = f.api("POST", "/expertise/topics", admin, 201, json={"name": "Terraform"}).json()
    assert made["suggested"] is True and made["people"] == 0
    assert f.api("POST", "/expertise/topics", admin, 201, json={"name": "terraform"}).json()["id"] == made["id"]
    cat = {t["name"]: t for t in f.api("GET", "/expertise/topics", admin, 200).json()}
    assert cat["AWS"]["people"] == 1 and cat["AWS"]["suggested"] is False
    assert "Terraform" in {t["name"] for t in f.api("GET", "/expertise/suggestions", emp, 200).json()["popular"]}
    f.api("PATCH", f"/expertise/topics/{cat['AWS']['id']}", admin, 200, json={"suggested": True})
    f.api("DELETE", f"/expertise/topics/{cat['Rude Word']['id']}", admin, 200)
    assert _names(f.api("GET", "/me/expertise", emp, 200).json()) == ["AWS"]   # removed from everyone
    f.api("GET", "/expertise/topics", emp, 403)
    f.api("DELETE", f"/expertise/topics/{cat['AWS']['id']}", emp, 403)
    f.api("POST", "/expertise/topics", emp, 403, json={"name": "Mine"})


def test_people_are_found_and_filtered_by_topic(f, admin):
    a, b, c = f.user("a@test.local", "Asha A"), f.user("b@test.local", "Bala B"), f.user("c@test.local", "Chen C")
    f.api("PUT", "/me/expertise", a, 200, json={"topics": ["AWS", "Linux"]})
    f.api("PUT", "/me/expertise", b, 200, json={"topics": ["AWS"]})
    f.api("PUT", "/me/expertise", c, 200, json={"topics": ["Windows"]})
    aws = next(t for t in f.api("GET", "/expertise/topics", admin, 200).json() if t["name"] == "AWS")
    page = f.api("GET", f"/employees?topic_id={aws['id']}", admin, 200).json()
    assert {e["full_name"] for e in page["items"]} == {"Asha A", "Bala B"}
    people = f.api("GET", "/expertise/people?topics=aws,linux,nothing", admin, 200).json()
    assert [(p["full_name"], p["matched"]) for p in people] == [("Asha A", ["AWS", "Linux"]), ("Bala B", ["AWS"])]
    f.api("GET", "/expertise/people?topics=aws", a, 403)


def test_a_topic_never_assigns_or_creates_an_examination(f, admin, db):
    emp = f.user("emp@test.local", "Esha Emp")
    before = (db.scalar(select(func.count()).select_from(Assessment)), db.scalar(select(func.count()).select_from(AssessmentAssignment)))
    f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["AWS"]})
    f.api("POST", "/expertise/assign", admin, 200, json={"topics": ["Linux"], "user_ids": [emp.id]})
    after = (db.scalar(select(func.count()).select_from(Assessment)), db.scalar(select(func.count()).select_from(AssessmentAssignment)))
    assert after == before == (0, 0)


def test_a_deleted_persons_topics_go_with_them(f, admin, db):
    emp = f.user("gone@test.local", "Gina Gone")
    f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["AWS"]})
    f.api("DELETE", f"/employees/{emp.id}", admin, 200, json={"confirm_name": "Gina Gone"})
    assert db.scalar(select(func.count()).select_from(UserTopic).where(UserTopic.user_id == emp.id)) == 0
    assert f.api("GET", "/expertise/people?topics=aws", admin, 200).json() == []


def test_an_examination_keeps_the_topics_it_covers(f, admin):
    """The create-exam wizard stores the chosen topics with its other wizard choices; they assign nobody."""
    body = {"name": "AWS Fundamentals", "kind": "one_time", "settings": {"studio": {"topics": ["EC2", "S3", "IAM"]}},
            "targets": {"department_ids": [], "designation_ids": [], "user_ids": []}}
    made = f.api("POST", "/assessments", admin, 201, json=body).json()
    got = f.api("GET", f"/assessments/{made['id']}", admin, 200).json()
    assert got["settings"]["studio"]["topics"] == ["EC2", "S3", "IAM"]
    assert got["targets"]["user_ids"] == []


def test_a_person_says_how_well_they_know_a_topic(f, admin):
    emp = f.user("lvl@test.local")
    out = f.api("PUT", "/me/expertise", emp, 200, json={"topics": ["Linux", "AWS"], "levels": {"linux": 3}}).json()["topics"]
    assert {t["name"]: t["level"] for t in out} == {"AWS": None, "Linux": 3}
    # A list saved without levels (an older page, an administrator) keeps the levels already given.
    out = f.api("PUT", f"/employees/{emp.id}/expertise", admin, 200, json={"topics": ["Linux", "Git"]}).json()["topics"]
    assert {t["name"]: t["level"] for t in out} == {"Git": None, "Linux": 3}
    f.api("PUT", "/me/expertise", emp, 422, json={"topics": ["Linux"], "levels": {"Linux": 4}})


def test_first_sign_in_suggests_the_skills_of_the_chosen_role(f, admin, db):
    from app.models import DepartmentCompetency, DesignationCompetency, Skill
    dept = f.api("POST", "/departments", admin, 201, json={"name": "Networking"}).json()["id"]
    desig = f.api("POST", "/designations", admin, 201, json={"name": "Network Engineer"}).json()["id"]
    names = {n: Skill(name=n) for n in ("Routing", "Switching", "API testing")}
    db.add_all(names.values())
    db.flush()
    db.add(DepartmentCompetency(department_id=dept, skill_id=names["Routing"].id, required_level=3))
    db.add(DesignationCompetency(designation_id=desig, skill_id=names["Switching"].id, required_level=3))
    db.commit()
    emp = f.user("new@test.local")
    out = f.api("GET", f"/expertise/suggestions?department_id={dept}&designation_id={desig}", emp, 200).json()
    assert [t["name"] for t in out["role"]] == ["Routing", "Switching"]
    assert f.api("GET", "/expertise/suggestions", emp, 200).json()["role"] == []
    f.api("POST", "/me/onboarding", emp, 200, json={"department_id": dept, "designation_id": desig, "topics": ["Routing"], "levels": {"Routing": 2}})
    assert f.api("GET", "/me/expertise", emp, 200).json()["topics"][0]["level"] == 2
    assert [t["name"] for t in f.api("GET", "/expertise/suggestions", emp, 200).json()["role"]] == ["Routing", "Switching"]
