"""One examination for many departments and people, with a personal paper for each person.

Audience: the whole organisation, several departments, added individuals and exclusions, each person once and only
people who can sit an exam. Personal papers: a rule with ``scope: "own_topics"`` draws each person's questions from
the skills their department and designation require plus the expertise topics they added themselves (matched to a
skill by name); every paper has the same number of questions and no question is shared. Publishing twice changes
nothing, and each assignment remembers the person's department, designation and topics at that moment."""
import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import (AssessmentAssignment, AssessmentVersion, Department, DepartmentCompetency, Designation,
                        DesignationCompetency, EmployeeProfile, Organization, Skill, User)
from app.services.scheduler import eligible_user_ids

from .conftest import ist


@pytest.fixture()
def company(f, admin, db):
    """DevOps (engineers: AWS + Linux; admins: Linux), Support (Windows), QA (Testing). 12 questions per skill, 4 of each difficulty."""
    clock.set_now(ist(2026, 12, 7, 17, 0))
    org_id = db.scalar(select(Organization.id))
    depts = {n: Department(organization_id=org_id, name=n) for n in ("DevOps", "Support", "QA")}
    desigs = {n: Designation(organization_id=org_id, name=n) for n in ("DevOps Engineer", "Linux Administrator",
                                                                       "Support Engineer", "QA Engineer")}
    skills = {n: Skill(name=n) for n in ("AWS", "Linux", "Windows", "Testing", "Docker")}
    db.add_all([*depts.values(), *desigs.values(), *skills.values()])
    db.commit()
    db.add_all([
        DepartmentCompetency(department_id=depts["DevOps"].id, skill_id=skills["Linux"].id),
        DesignationCompetency(designation_id=desigs["DevOps Engineer"].id, skill_id=skills["AWS"].id),
        DepartmentCompetency(department_id=depts["Support"].id, skill_id=skills["Windows"].id),
        DesignationCompetency(designation_id=desigs["QA Engineer"].id, skill_id=skills["Testing"].id),
    ])
    db.commit()
    for name, s in skills.items():
        for i in range(12):
            f.question(admin, f"{name} item{i} gamma{i} delta{i} {name.lower()}{i}", ["A", "B", "C"], [0], skill_id=s.id,
                       difficulty=("easy", "medium", "hard")[i % 3])

    def person(email, dept, desig):
        return f.user(email, department_id=depts[dept].id, designation_id=desigs[desig].id if desig else None)
    people = {
        "eng": person("eng@test.local", "DevOps", "DevOps Engineer"),
        "lin": person("lin@test.local", "DevOps", "Linux Administrator"),
        "sup": person("sup@test.local", "Support", "Support Engineer"),
        "qa": person("qa@test.local", "QA", "QA Engineer"),
    }
    return {"depts": depts, "desigs": desigs, "skills": skills, **people}


def _campaign(f, admin, targets, count=3, publish=200, **settings):
    s = {"duration_minutes": 20, "paper_mode": "unique", "blueprint": [{"scope": "own_topics", "count": count}],
         "shuffle_questions": False, "shuffle_options": False, "reminders_minutes": [], **settings}
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Monthly Technical Assessment", "settings": s,
                                                         "targets": targets}).json()
    r = f.api("POST", f"/assessments/{a['id']}/publish", admin, publish)
    return a, r.json()


# ---------------------------------------------------------------- audience

def test_whole_organisation_departments_individuals_and_exclusions(f, admin, db, company):
    c = company
    everyone = {c[k].id for k in ("eng", "lin", "sup", "qa")}
    assert eligible_user_ids(db, {"all_employees": True}) >= everyone
    two = {"department_ids": [c["depts"]["DevOps"].id, c["depts"]["QA"].id]}
    assert eligible_user_ids(db, two) == {c["eng"].id, c["lin"].id, c["qa"].id}
    # A person picked by department and again by name is one candidate; someone from outside can be added.
    plus = {**two, "user_ids": [c["eng"].id, c["sup"].id]}
    assert eligible_user_ids(db, plus) == everyone
    assert eligible_user_ids(db, {**plus, "exclude_user_ids": [c["lin"].id]}) == everyone - {c["lin"].id}
    assert c["lin"].id not in eligible_user_ids(db, {"all_employees": True, "exclude_user_ids": [c["lin"].id]})
    # People who cannot sit an exam are never candidates.
    db.get(User, c["qa"].id).status = "inactive"
    db.commit()
    assert c["qa"].id not in eligible_user_ids(db, {"all_employees": True})
    assert eligible_user_ids(db, {"user_ids": [c["qa"].id]}) == set()


def test_audience_preview_counts_each_person_once_and_names_incomplete_profiles(f, admin, db, company):
    c = company
    nobody = f.user("new@test.local", department_id=c["depts"]["QA"].id)  # no designation, no topics
    body = {"targets": {"department_ids": [d.id for d in c["depts"].values()], "user_ids": [c["eng"].id]}}
    p = f.api("POST", "/assessments/audience-preview", admin, 200, json=body).json()
    assert p["total"] == 5 and p["departments"] == 3 and p["designations"] == 4
    rows = {(r["department"], r["designation"]): r["candidates"] for r in p["rows"]}
    assert rows == {("DevOps", "DevOps Engineer"): 1, ("DevOps", "Linux Administrator"): 1,
                    ("Support", "Support Engineer"): 1, ("QA", "QA Engineer"): 1, ("QA", None): 1}
    by_id = {x["user_id"]: x for x in p["people"]}
    assert by_id[c["eng"].id]["topics"] == ["AWS", "Linux"] and by_id[c["lin"].id]["topics"] == ["Linux"]
    assert by_id[c["sup"].id]["topics"] == ["Windows"]
    assert p["complete"] == 4
    assert p["incomplete"] == [{"user_id": nobody.id, "name": nobody.full_name, "missing": ["designation", "topics"]}]
    f.api("POST", "/assessments/audience-preview", c["eng"], 403, json=body)


# ---------------------------------------------------------------- personal papers

def test_each_person_gets_an_equal_unique_paper_from_their_own_topics(f, admin, db, company):
    c = company
    f.api("PUT", "/me/expertise", c["lin"], 200, json={"topics": ["docker"]})  # the person's own topic counts too
    people = [c[k] for k in ("eng", "lin", "sup", "qa")]
    a, _ = _campaign(f, admin, {"all_employees": True})
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    assert inst["assigned"] == 4
    papers = {u.id: f.api("GET", f"/instances/{inst['id']}/allocation/papers/{u.id}", admin, 200).json() for u in people}
    assert all(len(p) == 3 for p in papers.values())
    ids = [q["question_id"] for p in papers.values() for q in p]
    assert len(ids) == len(set(ids)) == 12
    allowed = {c["eng"].id: {"AWS", "Linux"}, c["lin"].id: {"Linux", "Docker"}, c["sup"].id: {"Windows"},
               c["qa"].id: {"Testing"}}
    for uid, p in papers.items():
        assert {q["skill"] for q in p} <= allowed[uid], (uid, p)
    # One examination and one session in the administrator's list, four assignments inside it.
    assert len(f.api("GET", f"/instances?assessment_id={a['id']}", admin, 200).json()) == 1
    assert db.scalar(select(func.count()).select_from(AssessmentAssignment).where(
        AssessmentAssignment.instance_id == inst["id"])) == 4


def test_a_person_without_topics_blocks_publishing_and_is_named(f, admin, db, company):
    c = company
    bare = f.user("bare@test.local", "Bare Profile", department_id=c["depts"]["QA"].id)
    a, detail = _campaign(f, admin, {"department_ids": [c["depts"]["QA"].id]}, publish=409)
    msg = detail["detail"]["message"]
    assert "Bare Profile" in msg
    rows = [r for r in detail["detail"]["capacity"]["rows"] if r.get("user_id") == bare.id]
    assert rows and rows[0]["have"] == 0 and rows[0]["need"] == 3
    assert db.scalar(select(func.count()).select_from(AssessmentVersion).where(
        AssessmentVersion.assessment_id == a["id"])) == 0


def test_too_few_questions_for_a_topic_blocks_publishing_with_the_exact_shortage(f, admin, db, company):
    c = company
    for i in range(4):  # five support engineers need 15 Windows questions; 12 exist
        f.user(f"sup{i}@test.local", department_id=c["depts"]["Support"].id, designation_id=c["desigs"]["Support Engineer"].id)
    _, detail = _campaign(f, admin, {"department_ids": [c["depts"]["Support"].id]}, publish=409)
    cap = detail["detail"]["capacity"]
    assert cap["ok"] is False and cap["required"] == 15
    assert sum(r["need"] for r in cap["rows"]) == 15


def test_the_assignment_remembers_the_person_as_they_were_when_assigned(f, admin, db, company):
    c = company
    a, _ = _campaign(f, admin, {"user_ids": [c["eng"].id]})
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    before = f.api("GET", f"/instances/{inst['id']}/allocation/papers/{c['eng'].id}", admin, 200).json()
    # The person moves to Support afterwards: this examination keeps its paper and its record.
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == c["eng"].id))
    prof.department_id, prof.designation_id = c["depts"]["Support"].id, c["desigs"]["Support Engineer"].id
    db.commit()
    db.expire_all()
    asg = db.scalar(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst["id"]))
    assert (asg.department_id, asg.designation_id) == (c["depts"]["DevOps"].id, c["desigs"]["DevOps Engineer"].id)
    assert sorted(asg.topic_skill_ids) == sorted([c["skills"]["AWS"].id, c["skills"]["Linux"].id])
    assert f.api("GET", f"/instances/{inst['id']}/allocation/papers/{c['eng'].id}", admin, 200).json() == before
    row = f.api("GET", f"/instances/{inst['id']}/assignments?page=1", admin, 200).json()["items"][0]
    assert row["department"] == "DevOps" and row["designation"] == "DevOps Engineer"


# ---------------------------------------------------------------- publishing once

def test_publishing_twice_keeps_one_version_and_one_assignment_each(f, admin, db, company):
    a, _ = _campaign(f, admin, {"all_employees": True})
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    for _ in range(2):  # a double click, or the request sent again
        f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    assert db.scalar(select(func.count()).select_from(AssessmentVersion).where(
        AssessmentVersion.assessment_id == a["id"])) == 1
    assert len(f.api("GET", f"/instances?assessment_id={a['id']}", admin, 200).json()) == 1
    assert db.scalar(select(func.count()).select_from(AssessmentAssignment).where(
        AssessmentAssignment.instance_id == inst["id"])) == 4
    # A real change still makes a new version.
    f.api("PUT", f"/assessments/{a['id']}", admin, 200, json={"name": "Monthly Technical Assessment", "settings": {
        **f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["settings"], "duration_minutes": 30},
        "targets": {"all_employees": True}})
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    assert db.scalar(select(func.count()).select_from(AssessmentVersion).where(
        AssessmentVersion.assessment_id == a["id"])) == 2


# ---------------------------------------------------------------- one call from the builder

def test_one_request_creates_publishes_and_gives_everyone_a_personal_paper(f, admin, db, company):
    c = company
    body = {"template": "quick_check", "name": "Monthly Technical Assessment", "question_count": 3, "window_hours": 24,
            "all_employees": True, "exclude_user_ids": [c["qa"].id], "personal_topics": True, "unique_papers": True}   # strict: no question given to two people
    out = f.api("POST", "/assessments/quick-create", admin, 201, json=body).json()
    assert out["status"] == "published" and out["people"] == 3 and out["questions"] == 3
    a = f.api("GET", f"/assessments/{out['assessment_id']}", admin, 200).json()
    assert a["targets"]["all_employees"] is True and a["targets"]["exclude_user_ids"] == [c["qa"].id]
    assert a["settings"]["paper_mode"] == "unique"
    assert {r["scope"] for r in a["settings"]["blueprint"]} == {"own_topics"}
    assert sum(r["count"] for r in a["settings"]["blueprint"]) == 3
    people = [c[k] for k in ("eng", "lin", "sup")]
    papers = [f.api("GET", f"/instances/{out['instance_id']}/allocation/papers/{u.id}", admin, 200).json() for u in people]
    ids = [q["question_id"] for p in papers for q in p]
    assert [len(p) for p in papers] == [3, 3, 3] and len(set(ids)) == 9
    assert {q["skill"] for q in papers[2]} == {"Windows"}
    shape = [sorted(q["difficulty"] for q in p) for p in papers]  # the same difficulty mix for everyone
    assert shape[0] == shape[1] == shape[2]
    # The excluded person has no assignment; each person sees only their own examination.
    mine = lambda u: [x for x in f.api("GET", "/my/assessments", u, 200).json()["items"] if x["instance_id"] == out["instance_id"]]  # noqa: E731
    assert len(mine(c["eng"])) == 1 and mine(c["qa"]) == []
    f.api("GET", f"/instances/{out['instance_id']}/allocation/papers/{c['lin'].id}", c["eng"], 403)


def test_one_request_keeps_nothing_when_someone_has_no_topics(f, admin, db, company):
    c = company
    f.user("bare@test.local", "Bare Profile", department_id=c["depts"]["QA"].id)
    before = db.scalar(select(func.count()).select_from(AssessmentVersion))
    body = {"template": "quick_check", "name": "Blocked", "question_count": 3, "window_hours": 24,
            "department_ids": [c["depts"]["QA"].id], "personal_topics": True}
    r = f.api("POST", "/assessments/quick-create", admin, 409, json=body).json()
    assert "Bare Profile" in str(r["detail"])
    assert db.scalar(select(func.count()).select_from(AssessmentVersion)) == before
    assert not [a for a in f.api("GET", "/assessments?page=1", admin, 200).json()["items"] if a["name"] == "Blocked"]


# ---------------------------------------------------------------- monitoring one examination

def test_candidates_can_be_filtered_and_reminded_once(f, admin, db, company):
    from app.models import EmailNotificationJob, Notification
    c = company
    body = {"template": "quick_check", "name": "Monthly Technical Assessment", "question_count": 3, "window_hours": 24,
            "all_employees": True, "personal_topics": True}
    iid = f.api("POST", "/assessments/quick-create", admin, 201, json=body).json()["instance_id"]
    rows = f.api("GET", f"/instances/{iid}/assignments?page=1&designation_id={c['desigs']['QA Engineer'].id}", admin, 200).json()
    assert rows["total"] == 1 and rows["items"][0]["full_name"] == c["qa"].full_name
    rows = f.api("GET", f"/instances/{iid}/assignments?page=1&department_id={c['depts']['DevOps'].id}", admin, 200).json()
    assert rows["total"] == 2 and {r["designation"] for r in rows["items"]} == {"DevOps Engineer", "Linux Administrator"}
    detail = f.api("GET", f"/instances/{iid}", admin, 200).json()
    assert detail["assigned"] == 4 and detail["average_percent"] is None and detail["evaluated"] == 0

    def reminders():
        db.expire_all()
        return (db.scalar(select(func.count()).select_from(Notification).where(Notification.dedupe_key.like(f"nudge:{iid}:%"))),
                db.scalar(select(func.count()).select_from(EmailNotificationJob).where(
                    EmailNotificationJob.dedupe_key.like(f"email:nudge:{iid}:%"))))
    out = f.api("POST", f"/instances/{iid}/remind", admin, 200).json()
    assert out == {"reminded": 4, "already_reminded": 0} and reminders() == (4, 4)
    # Pressing it again straight away tells nobody twice.
    out = f.api("POST", f"/instances/{iid}/remind", admin, 200).json()
    assert out == {"reminded": 0, "already_reminded": 4} and reminders() == (4, 4)
    f.api("POST", f"/instances/{iid}/remind", c["eng"], 403)


def test_people_who_can_see_the_answers_are_not_offered_as_candidates(f, admin, company):
    c = company
    setter = f.user("setter@test.local", "Question Setter", roles=("assessment_manager",))
    everyone = {p["id"] for p in f.api("GET", "/employees/options", admin, 200).json()}
    assert {admin.id, setter.id, c["eng"].id} <= everyone
    sitters = {p["id"] for p in f.api("GET", "/employees/options?can_sit=true", admin, 200).json()}
    assert c["eng"].id in sitters and admin.id not in sitters and setter.id not in sitters


# ---------------------------------------------------------------- the checks see the same people as the examination

def test_the_live_check_counts_the_whole_organisation_and_the_people_left_out(f, admin, company):
    c = company
    body = {"template": "custom", "skill_ids": [c["skills"]["Linux"].id], "questions": 3, "unique_papers": True}
    check = lambda **who: f.api("POST", "/assessment-templates/precheck", admin, 200, json={**body, **who}).json()  # noqa: E731
    assert check(all_employees=True)["people_count"] == 4
    assert check(all_employees=True, exclude_user_ids=[c["qa"].id])["people_count"] == 3
    # Five questions each for four people is 20 different questions; the bank has 12 about Linux.
    assert check(all_employees=True, questions=5)["ok"] is False


def test_questions_someone_already_had_are_refused_for_the_whole_organisation_too(f, admin, db, company):
    c = company
    first = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "quick_check", "name": "First", "question_count": 3, "window_hours": 24,
        "user_ids": [c["eng"].id], "personal_topics": True, "unique_papers": True}).json()
    had = f.api("GET", f"/instances/{first['instance_id']}/allocation/papers/{c['eng'].id}", admin, 200).json()[0]["question_id"]
    seen = f.api("POST", "/assessment-templates/seen", admin, 200, json={"question_ids": [had], "all_employees": True}).json()
    assert seen[0]["count"] == 1
    again = {"template": "quick_check", "name": "Again", "question_ids": [had], "window_hours": 24, "all_employees": True}
    assert "already seen" in f.api("POST", "/assessments/quick-create", admin, 409, json=again).json()["detail"]
    # Leaving that person out makes the same question new to everyone who sits it.
    f.api("POST", "/assessments/quick-create", admin, 201, json={**again, "exclude_user_ids": [c["eng"].id]})


def test_an_unexpected_failure_while_publishing_leaves_no_half_made_exam(f, admin, db, company, monkeypatch):
    from app.models import Assessment
    from app.modules.assessments import service

    def boom(*a, **k):
        raise RuntimeError("database went away")
    monkeypatch.setattr(service, "create_schedule", boom)
    body = {"template": "quick_check", "name": "Half made", "question_count": 3, "window_hours": 24,
            "all_employees": True, "personal_topics": True}
    f.api("POST", "/assessments/quick-create", admin, 500, json=body)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Assessment)) == 0
    monkeypatch.undo()
    f.api("POST", "/assessments/quick-create", admin, 201, json=body)


# ---------------------------------------------------------------- sharing questions between people

def test_when_sharing_is_chosen_people_may_share_questions_but_never_get_one_twice(f, admin, db, company):
    c = company
    for i in range(5):  # six support engineers and 12 Windows questions: strict papers would need 18
        f.user(f"more{i}@test.local", department_id=c["depts"]["Support"].id, designation_id=c["desigs"]["Support Engineer"].id)
    body = {"template": "quick_check", "name": "Windows check", "question_count": 3, "window_hours": 24, "mode": "normal",
            "department_ids": [c["depts"]["Support"].id], "personal_topics": True}
    strict = f.api("POST", "/assessments/quick-create", admin, 409, json=body).json()  # the default
    assert "18" in strict["detail"]
    body["unique_papers"] = False
    out = f.api("POST", "/assessments/quick-create", admin, 201, json=body).json()
    assert out["people"] == 6
    s = f.api("GET", f"/assessments/{out['assessment_id']}", admin, 200).json()["settings"]
    assert s["paper_mode"] == "shared" and s["blueprint"][0]["scope"] == "own_topics"
    clock.set_now(ist(2026, 12, 7, 17, 5))
    st = f.api("POST", f"/exams/{out['instance_id']}/start", c["sup"], 200).json()
    ids = [q["id"] for q in st["questions"]]
    assert len(ids) == len(set(ids)) == 3
    from app.models import AttemptQuestion
    rows = db.scalars(select(AttemptQuestion).where(AttemptQuestion.attempt_id == st["attempt"]["id"])).all()
    assert {q.skill_id for q in rows} == {c["skills"]["Windows"].id}         # still only their own topics
    # Someone with nothing to be asked about still blocks it, by name.
    f.user("bare2@test.local", "Bare Again", department_id=c["depts"]["QA"].id)
    r = f.api("POST", "/assessments/quick-create", admin, 409, json={**body, "department_ids": [c["depts"]["QA"].id]}).json()
    assert "Bare Again" in r["detail"]


def test_the_same_request_sent_twice_creates_one_examination(f, admin, db, company):
    from app.models import Assessment
    body = {"template": "quick_check", "name": "Once", "question_count": 3, "window_hours": 24, "all_employees": True,
            "personal_topics": True, "unique_papers": False, "request_key": "builder-7f3a"}
    first = f.api("POST", "/assessments/quick-create", admin, 201, json=body).json()
    assert f.api("POST", "/assessments/quick-create", admin, 201, json=body).json() == first
    assert db.scalar(select(func.count()).select_from(Assessment)) == 1
    # A refused request is not remembered: once the cause is fixed, the same key works.
    bad = {**body, "request_key": "builder-9c1b", "question_count": 90}
    f.api("POST", "/assessments/quick-create", admin, 409, json=bad)
    f.api("POST", "/assessments/quick-create", admin, 201, json={**bad, "question_count": 3})
    f.api("POST", "/assessments/quick-create", admin, 201, json={**body, "request_key": "another"})
    assert db.scalar(select(func.count()).select_from(Assessment)) == 3


def test_the_monitoring_page_counts_mails_and_exports_everyone(f, admin, db, company):
    """Counts of queued, sent and failed messages, and a CSV with one line per person and the state of their mail."""
    from app.models import EmailNotificationJob
    c = company
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "quick_check", "name": "=Export check", "skill_ids": [c["skills"]["AWS"].id], "question_count": 2, "duration_minutes": 20, "publish_mode": "now",
        "user_ids": [c["eng"].id, c["qa"].id]}).json()
    iid = out["instances"][0]["id"] if out.get("instances") else out["instance_id"]
    jobs = [j for j in db.scalars(select(EmailNotificationJob)).all() if j.dedupe_key and j.dedupe_key.split(":")[2:3] == [str(iid)]]
    assert len(jobs) == 2
    jobs[0].status = "failed"
    db.commit()
    assert f.api("GET", f"/instances/{iid}", admin, 200).json()["emails"] == {"failed": 1, "queued": 1}
    r = f.api("GET", f"/instances/{iid}/export", admin, 200)
    assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert "E-mail" in lines[2] and len(lines) == 5
    assert sorted(x.split(",")[4] for x in lines[3:]) == ["failed", "queued"]
    f.api("GET", f"/instances/{iid}/export", c["eng"], 403)


def test_someone_with_one_topic_is_served_before_someone_with_a_choice(f, admin, db, company):
    """The engineer may be asked about AWS or Linux, the newcomer about AWS only. The four easy AWS questions are the
    newcomer's; the engineer gets Linux. Served in the order of the list, the engineer would have used them up."""
    c = company
    new = f.user("new@test.local", department_id=c["depts"]["QA"].id, designation_id=c["desigs"]["DevOps Engineer"].id)

    def check(n):
        return f.api("POST", "/assessment-templates/precheck", admin, 200, json={
            "template": "custom", "personal_topics": True, "user_ids": [c["eng"].id, new.id], "questions": n, "unique_papers": True,
            "level": "intermediate", "mix": {"easy": 1, "medium": 0, "hard": 0}}).json()
    assert check(4)["ok"], check(4)["message"]
    assert check(5)["shortage"][0]["skill"] == "AWS"
