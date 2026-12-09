"""Unique (zero-overlap) exam papers: capacity, allocation, verification, replacement and hooks."""
import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import (AssessmentInstance, Attempt, AttemptQuestion, Notification, Question, QuestionAllocation,
                        Skill)
from app.modules.question_allocation import service as allocation

from .conftest import ist


@pytest.fixture()
def bank(f, admin, db):
    """AWS: 9 medium + 3 hard; Azure: 3 medium. Blueprint used below: 2 AWS medium + 1 AWS hard per paper."""
    clock.set_now(ist(2026, 12, 7, 17, 0))
    aws, azure = Skill(name="AWS"), Skill(name="Azure")
    db.add_all([aws, azure])
    db.commit()

    def make(skill, diff, n, tag):
        return [f.question(admin, f"{tag} {diff} topic{i} alpha{i} beta{i}", ["A", "B", "C"], [0], skill_id=skill.id,
                           difficulty=diff)["id"] for i in range(n)]
    return {"aws": aws, "azure": azure, "aws_medium": make(aws, "medium", 9, "aws"),
            "aws_hard": make(aws, "hard", 3, "aws"), "azure_medium": make(azure, "medium", 3, "azure")}


def _blueprint(bank):
    return [{"skill_id": bank["aws"].id, "difficulty": "medium", "count": 2},
            {"skill_id": bank["aws"].id, "difficulty": "hard", "count": 1}]


def _assessment(f, admin, users, blueprint, publish=True, **settings):
    s = {"duration_minutes": 15, "paper_mode": "unique", "blueprint": blueprint, "shuffle_questions": False,
         "shuffle_options": False, "reminders_minutes": [], **settings}
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Unique check", "settings": s,
                                                         "targets": {"user_ids": [u.id for u in users]}}).json()
    if publish:
        f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    return a


def _people(f, n, prefix="emp"):
    return [f.user(f"{prefix}{i}@test.local", f"{prefix.title()} {i}") for i in range(n)]


def _papers(f, admin, inst_id, users, attempt_no=1):
    return {u.id: f.api("GET", f"/instances/{inst_id}/allocation/papers/{u.id}?attempt_no={attempt_no}", admin, 200).json()
            for u in users}


def _rows(db, inst_id):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(QuestionAllocation).where(
        QuestionAllocation.instance_id == inst_id)) or 0


def test_capacity_ok_and_short(f, admin, bank):
    users = _people(f, 4)
    a = _assessment(f, admin, users, _blueprint(bank), publish=False)
    cap = f.api("POST", f"/assessments/{a['id']}/validate", admin, 200).json()["capacity"]
    assert cap["mode"] == "unique" and cap["employees"] == 4 and cap["per_paper"] == 3
    assert cap["attempts_reserved"] == 1 and cap["required"] == 12 and not cap["ok"]
    assert cap["rows"] == [{"label": "AWS · medium", "need": 8, "have": 9}, {"label": "AWS · hard", "need": 4, "have": 3}]
    assert cap["max_employees"] == 3
    assert "Reduce the group to 3" in cap["suggestions"]
    assert "Add 1 more AWS · hard questions" in cap["suggestions"]
    r = f.api("POST", f"/assessments/{a['id']}/publish", admin, 409).json()["detail"]
    assert "Reduce the group to 3" in r["message"] and r["capacity"]["ok"] is False

    a2 = _assessment(f, admin, users[:3], _blueprint(bank), publish=False)
    cap = f.api("POST", f"/assessments/{a2['id']}/validate", admin, 200).json()["capacity"]
    assert cap["ok"] and cap["required"] == 9 and cap["suggestions"] == [] and cap["max_employees"] == 3

    # Retakes reserve their own disjoint papers.
    a3 = _assessment(f, admin, users[:2], _blueprint(bank), publish=False, max_attempts=2)
    cap = f.api("POST", f"/assessments/{a3['id']}/validate", admin, 200).json()["capacity"]
    assert cap["attempts_reserved"] == 2 and cap["required"] == 12 and not cap["ok"] and cap["max_employees"] == 1
    assert any("disjoint retakes" in s for s in cap["suggestions"])


def test_unique_requires_blueprint(f, admin, bank):
    s = {"paper_mode": "unique", "question_ids": bank["aws_medium"][:2]}
    f.api("POST", "/assessments", admin, 422, json={"name": "X", "settings": s, "targets": {}})
    f.api("POST", "/assessments", admin, 422, json={"name": "X", "settings": {"paper_mode": "bogus"}, "targets": {}})


def test_scheduler_allocates_disjoint_papers_idempotently(f, admin, bank, db):
    users = _people(f, 3)
    a = _assessment(f, admin, users, _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    assert inst["paper_mode"] == "unique"
    assert f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["paper_mode"] == "unique"
    rep = f.api("GET", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert len(rep["papers"]) == 3 and rep["verification"]["ok"]
    assert all(c["ok"] for c in rep["verification"]["checks"]) and len(rep["verification"]["checks"]) == 4
    p0 = rep["papers"][0]
    assert {"user_id", "name", "department", "employee_code", "attempt_no", "question_count", "unique_count",
            "allocated_at", "replacements", "started"} <= set(p0)
    assert p0["question_count"] == 3 and p0["unique_count"] == 3 and p0["started"] is False
    papers = _papers(f, admin, inst["id"], users)
    ids = [x["question_id"] for p in papers.values() for x in p]
    assert len(ids) == 9 and len(set(ids)) == 9
    for p in papers.values():
        assert sorted((x["skill"], x["difficulty"]) for x in p) == [("AWS", "hard"), ("AWS", "medium"), ("AWS", "medium")]
    # Second call changes nothing.
    again = f.api("POST", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert _papers(f, admin, inst["id"], users) == papers
    assert again["capacity"]["papers_allocated"] == 3 and _rows(db, inst["id"]) == 9


def test_short_pool_refuses_writes_nothing_and_notifies(f, admin, bank, db):
    users = _people(f, 3)
    a = _assessment(f, admin, users, _blueprint(bank))
    # The pool shrinks after publishing: one hard question is archived.
    f.api("POST", f"/questions/{bank['aws_hard'][0]}/archive", admin, 200)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)  # generation must not crash
    assert _rows(db, inst["id"]) == 0
    note = db.scalar(select(Notification).where(Notification.user_id == admin.id,
                                                Notification.title.like("Not enough questions%")))
    assert note and "Reduce the group to 2" in note.body
    r = f.api("POST", f"/instances/{inst['id']}/allocation", admin, 409).json()["detail"]
    assert r["capacity"]["ok"] is False and r["capacity"]["rows"][1] == {"label": "AWS · hard", "need": 3, "have": 2}
    assert _rows(db, inst["id"]) == 0
    rep = f.api("GET", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert rep["verification"] is None and rep["papers"] == []


def test_exact_duplicates_excluded_and_duplicates_endpoint(f, admin, bank, db):
    aws = bank["aws"].id
    orig = f.question(admin, "What does S3 stand for?", ["Simple Storage Service", "Other"], [0], skill_id=aws,
                      difficulty="hard")
    copy = f.question(admin, "what does s3 STAND for", ["Simple Storage Service", "Something"], [0], skill_id=aws,
                      difficulty="hard")
    long = "which managed service stores large binary objects durably across many availability zones by default"
    s1 = f.question(admin, long, ["S3", "EBS"], [0], skill_id=aws)
    s2 = f.question(admin, long + " today", ["S3", "EFS"], [0], skill_id=aws)
    settings = {"paper_mode": "unique", "blueprint": [{"skill_id": aws, "difficulty": "hard", "count": 1}]}
    pool = allocation._eligible(db, allocation.merged_settings(settings), None)
    ids = {q.id for q in pool}
    assert orig["id"] in ids and copy["id"] not in ids
    cap = allocation.capacity_for_settings(db, settings, 10)
    assert cap["rows"][0]["have"] == 4  # 3 hard + the original, not its copy
    dup = f.api("GET", "/questions/duplicates", admin, 200).json()
    assert {"kept": {"id": orig["id"], "text": orig["title"]}, "copies": [{"id": copy["id"], "text": copy["title"]}]} in dup["exact"]
    pair = next(p for p in dup["similar"] if p["a"]["id"] == s1["id"])
    assert pair["b"]["id"] == s2["id"] and pair["score"] >= 0.85 and pair["a"]["status"] == "active"
    assert not any({p["a"]["id"], p["b"]["id"]} == {orig["id"], copy["id"]} for p in dup["similar"])


def test_lookback_excludes_recently_served(f, admin, bank, db):
    emp = _people(f, 1)[0]
    a = _assessment(f, admin, [emp], _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    f.api("POST", f"/exams/{inst['id']}/start", emp, 200)
    served = set(db.scalars(select(AttemptQuestion.question_id)))
    assert len(served) == 3
    clock.set_now(ist(2026, 12, 9, 10, 0))
    s = {"paper_mode": "unique", "blueprint": _blueprint(bank), "lookback_days": 7}
    assert not served & {q.id for q in allocation._eligible(db, allocation.merged_settings(s), None)}
    assert allocation.capacity_for_settings(db, s, 1)["eligible"] == 12 - 3
    s["lookback_days"] = 1  # the attempt was two days ago
    assert allocation.capacity_for_settings(db, s, 1)["eligible"] == 12


def _start(f, emp, inst_id):
    return f.api("POST", f"/exams/{inst_id}/start", emp, 200).json()


def test_start_uses_allocated_paper_and_retake_gets_fresh_one(f, admin, bank, db):
    users = _people(f, 2)
    a = _assessment(f, admin, users, _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    papers = _papers(f, admin, inst["id"], users)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = _start(f, users[0], inst["id"])
    served = [aq.question_id for aq in db.scalars(select(AttemptQuestion).where(
        AttemptQuestion.attempt_id == st["attempt"]["id"]).order_by(AttemptQuestion.position))]
    assert served == [x["question_id"] for x in papers[users[0].id]]
    assert all("is_correct" not in o for q in st["questions"] for o in q["options"])
    # Submit, grant a retake, start again: a brand new paper, disjoint from every other.
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", users[0], 200,
          headers={"X-Exam-Session": st["session_token"]})
    asg = f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["assignments"]
    asg_id = next(x["assignment_id"] for x in asg if x["user_id"] == users[0].id)
    f.api("POST", f"/assignments/{asg_id}/grant-retake", admin, 200, json={"extra_attempts": 1, "reason": "network"})
    st2 = _start(f, users[0], inst["id"])
    retake = {aq.question_id for aq in db.scalars(select(AttemptQuestion).where(
        AttemptQuestion.attempt_id == st2["attempt"]["id"]))}
    others = {x["question_id"] for p in papers.values() for x in p}
    assert len(retake) == 3 and not retake & others
    rep = f.api("GET", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert rep["verification"]["ok"] and len(rep["papers"]) == 3
    assert {(p["user_id"], p["attempt_no"], p["started"]) for p in rep["papers"]} == {
        (users[0].id, 1, True), (users[0].id, 2, True), (users[1].id, 1, False)}


def test_replace_swaps_blocks_and_refuses_after_start(f, admin, bank, db):
    users = _people(f, 2)
    a = _assessment(f, admin, users, _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    before = _papers(f, admin, inst["id"], users)
    used = {x["question_id"] for p in before.values() for x in p}
    old = next(x for x in before[users[1].id] if x["difficulty"] == "hard")
    rep = f.api("POST", f"/instances/{inst['id']}/allocation/replace", admin, 200,
                json={"question_id": old["question_id"], "reason": "Leaked on a forum"}).json()
    assert rep["verification"]["ok"]
    r = rep["replacements"][0]
    assert r["old_question_id"] == old["question_id"] and r["reason"] == "Leaked on a forum"
    assert r["user_id"] == users[1].id and r["new_question_id"] not in used
    assert db.get(Question, r["new_question_id"]).difficulty == "hard"
    db.expire_all()
    assert db.get(Question, old["question_id"]).status == allocation.BLOCKED_STATUS
    after = _papers(f, admin, inst["id"], [users[1]])[users[1].id]
    at_pos = [x for x in after if x["position"] == old["position"]]
    assert {(x["question_id"], x["status"]) for x in at_pos} == {(old["question_id"], "replaced"),
                                                                 (r["new_question_id"], "reserved")}
    assert next(p for p in rep["papers"] if p["user_id"] == users[1].id)["replacements"] == 1
    # Once the paper has started it is frozen.
    clock.set_now(ist(2026, 12, 7, 18, 0))
    _start(f, users[0], inst["id"])
    q0 = before[users[0].id][0]["question_id"]
    f.api("POST", f"/instances/{inst['id']}/allocation/replace", admin, 409, json={"question_id": q0, "reason": "too late"})
    # Nothing left to replace with: the third hard question is the only spare and is now used.
    spare_hard = r["new_question_id"]
    assert spare_hard
    last = f.api("POST", f"/instances/{inst['id']}/allocation/replace", admin, 409,
                 json={"question_id": spare_hard, "reason": "Another leak"}).json()["detail"]
    assert "No unused" in last


def test_release_keeps_started_papers(f, admin, bank, db):
    users = _people(f, 2)
    a = _assessment(f, admin, users, _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    _start(f, users[0], inst["id"])
    rep = f.api("DELETE", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert [(p["user_id"], p["started"]) for p in rep["papers"]] == [(users[0].id, True)]
    assert _rows(db, inst["id"]) == 3
    # The released employee gets a fresh paper when they start.
    _start(f, users[1], inst["id"])
    rep = f.api("GET", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert len(rep["papers"]) == 2 and rep["verification"]["ok"]


def test_verify_detects_overlap(f, admin, bank, db):
    users = _people(f, 2)
    a = _assessment(f, admin, users, _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    instance = db.get(AssessmentInstance, inst["id"])
    assert allocation.verify(db, instance)["ok"]
    # Corrupt one paper with an off-blueprint question that duplicates the text of another paper.
    rows = list(db.scalars(select(QuestionAllocation).where(QuestionAllocation.instance_id == inst["id"],
                                                            QuestionAllocation.user_id == users[0].id)))
    other = db.scalar(select(QuestionAllocation).where(QuestionAllocation.instance_id == inst["id"],
                                                       QuestionAllocation.user_id == users[1].id))
    src = db.get(Question, other.question_id)
    clone = Question(qtype="single", title=src.title.upper() + "!!", difficulty="easy", fingerprint="x", status="active")
    db.add(clone)
    db.flush()
    rows[0].question_id = clone.id
    db.commit()
    v = allocation.verify(db, instance)
    assert not v["ok"]
    by = {c["label"]: c["ok"] for c in v["checks"]}
    assert by["No question appears in more than one paper"]
    assert not by["No identical question text appears in more than one paper"]
    assert not by["Every paper matches the blueprint"]


def test_papers_endpoint_has_no_answer_keys(f, admin, bank):
    users = _people(f, 1)
    a = _assessment(f, admin, users, _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    r = f.api("GET", f"/instances/{inst['id']}/allocation/papers/{users[0].id}", admin, 200)
    for item in r.json():
        assert set(item) == {"position", "question_id", "text", "skill", "category", "difficulty", "status"}
    assert "is_correct" not in r.text and "options" not in r.text


def test_rbac(f, admin, bank):
    users = _people(f, 1)
    a = _assessment(f, admin, users, _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    emp = users[0]
    base = f"/instances/{inst['id']}/allocation"
    f.api("GET", base, emp, 403)
    f.api("POST", base, emp, 403)
    f.api("DELETE", base, emp, 403)
    f.api("POST", base + "/replace", emp, 403, json={"question_id": 1, "reason": "nope"})
    f.api("GET", f"{base}/papers/{emp.id}", emp, 403)
    f.api("GET", "/questions/duplicates", emp, 403)
    # Assessment Reviewers are assignment-scoped (D-009): without an assigned case in this session, 403.
    reviewer = f.user("rev@test.local", roles=("exam_reviewer",))
    f.api("GET", base, reviewer, 403)
    f.api("POST", base, reviewer, 403)
    manager = f.user("am@test.local", roles=("assessment_manager",))
    f.api("GET", base, manager, 200)


def test_add_people_allocates_late_joiner(f, admin, bank, db):
    users = _people(f, 2)
    a = _assessment(f, admin, users[:1], _blueprint(bank))
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    f.api("POST", f"/instances/{inst['id']}/assign", admin, 200, json={"user_ids": [users[1].id]})
    rep = f.api("GET", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert len(rep["papers"]) == 2 and rep["verification"]["ok"]
    assert db.scalar(select(func.count()).select_from(Attempt)) == 0
