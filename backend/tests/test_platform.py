"""Skills, work, goals, performance, development, RBAC, registration, scheduling, reports."""
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import (AssessmentInstance, AssessmentSchedule, AuditLog, DepartmentMembership, EmailNotificationJob,
                        EmployeeInvitation, PerformanceRatingHistory)
from app.services import scheduler
from app.modules.performance.service import combine

from .conftest import PASSWORD, ist


@pytest.fixture()
def org(f, admin):
    clock.set_now(datetime(2026, 11, 20, 6, 0, tzinfo=timezone.utc))
    devops = f.api("POST", "/departments", admin, 201, json={"name": "DevOps"}).json()
    qa = f.api("POST", "/departments", admin, 201, json={"name": "Testing / QA"}).json()
    eng = f.api("POST", "/designations", admin, 201, json={"name": "DevOps Engineer", "department_ids": [devops["id"]]}).json()
    aws = f.api("POST", "/skills", admin, 201, json={"name": "AWS", "department_requirements": [
        {"department_id": devops["id"], "required_level": 3}]}).json()
    linux = f.api("POST", "/skills", admin, 201, json={"name": "Linux", "department_requirements": [
        {"department_id": devops["id"], "required_level": 4}]}).json()
    testing = f.api("POST", "/skills", admin, 201, json={"name": "Test case design", "department_requirements": [
        {"department_id": qa["id"], "required_level": 3}]}).json()
    f.api("PUT", f"/designations/{eng['id']}/competencies", admin, 200, json=[{"skill_id": aws["id"], "required_level": 4}])
    lead = f.user("lead@test.local", "Team Lead", roles=("team_lead", "department_head"),
                  department_id=devops["id"])
    f.api("PUT", f"/departments/{devops['id']}", admin, 200, json={"name": "DevOps", "head_user_id": lead.id})
    emp = f.user("dev@test.local", "Dev Employee", department_id=devops["id"], designation_id=eng["id"], manager_id=lead.id)
    tester = f.user("qa@test.local", "QA Employee", department_id=qa["id"])
    return dict(devops=devops, qa=qa, eng=eng, aws=aws, linux=linux, testing=testing, lead=lead, emp=emp, tester=tester)


# ---------------------------------------------------------------- organization

def test_departments_are_dynamic_and_unique(f, admin, org):
    f.api("POST", "/departments", admin, 409, json={"name": "devops"})
    f.api("POST", f"/departments/{org['qa']['id']}/deactivate", admin, 200)
    names = [d["name"] for d in f.api("GET", "/departments", admin, 200).json()]
    assert "Testing / QA" not in names
    f.api("POST", "/departments", org["emp"], 403, json={"name": "Shadow IT"})


def test_department_transfer_preserves_history(f, admin, org, db):
    f.api("PUT", f"/employees/{org['emp'].id}", admin, 200, json={"department_id": org["qa"]["id"]})
    f.api("PUT", f"/employees/{org['emp'].id}", admin, 200, json={"department_id": org["devops"]["id"]})
    hist = f.api("GET", f"/memberships/{org['emp'].id}", admin, 200).json()
    assert [h["department"] for h in hist][:2] == ["DevOps", "Testing / QA"]
    assert sum(1 for h in hist if h["ended_at"] is None) == 1


# ---------------------------------------------------------------- skills

def test_required_skills_depend_on_department_and_designation(f, admin, org):
    dev = {r["skill"]: r for r in f.api("GET", f"/employees/{org['emp'].id}/skills", org["emp"], 200).json()}
    qa = {r["skill"]: r for r in f.api("GET", f"/employees/{org['tester'].id}/skills", org["tester"], 200).json()}
    assert set(dev) == {"AWS", "Linux"} and set(qa) == {"Test case design"}
    assert dev["AWS"]["required_level"] == 4 and dev["AWS"]["required_source"] == "designation"
    assert dev["Linux"]["required_level"] == 4 and dev["Linux"]["gap"] == 4


def test_skill_gap_and_official_rating_require_evidence(f, admin, org):
    emp, lead, aws = org["emp"], org["lead"], org["aws"]["id"]
    f.api("POST", f"/employees/{emp.id}/skills/{aws}/rating", emp, 200, json={"rating_type": "self", "level": 5})
    f.api("POST", f"/employees/{emp.id}/skills/{aws}/rating", emp, 403, json={"rating_type": "manager", "level": 5, "reason": "x"})
    r = f.api("POST", f"/employees/{emp.id}/skills/{aws}/rating", lead, 422,
              json={"rating_type": "official", "level": 3, "reason": "Baseline"})
    assert "evidence" in r.json()["detail"]
    ev1 = f.api("POST", f"/employees/{emp.id}/skills/{aws}/evidence", lead, 201,
                json={"source_type": "review", "score": 60, "note": "Structured competency review"}).json()
    f.api("POST", f"/employees/{emp.id}/skills/{aws}/rating", lead, 200,
          json={"rating_type": "official", "level": 3, "reason": "Baseline review", "evidence_ids": [ev1["id"]]})
    # Advanced needs two non-manager evidence items: one review is not enough.
    r = f.api("POST", f"/employees/{emp.id}/skills/{aws}/rating", lead, 422,
              json={"rating_type": "official", "level": 4, "reason": "Great exam", "evidence_ids": [ev1["id"]]})
    assert "Advanced" in r.json()["detail"]
    row = {x["skill"]: x for x in f.api("GET", f"/employees/{emp.id}/skills", emp, 200).json()}["AWS"]
    assert (row["current_level"], row["self_rating"], row["gap"]) == (3, 5, 1)
    hist = f.api("GET", f"/employees/{emp.id}/skills/{aws}/evidence", lead, 200).json()["history"]
    assert {h["rating_type"] for h in hist} == {"self", "official"}


def test_skill_matrix_respects_scope(f, admin, org):
    m = f.api("GET", "/skills/matrix", org["lead"], 200).json()
    assert [e["full_name"] for e in m["employees"]] == ["Dev Employee"]
    full = f.api("GET", "/skills/matrix", admin, 200).json()
    assert len(full["employees"]) >= 3


# ---------------------------------------------------------------- work & goals

def test_work_completion_and_quality_are_separate(f, admin, org):
    emp, lead = org["emp"], org["lead"]
    w = f.api("POST", "/work-items", lead, 201, json={"title": "Patch servers", "assignee_id": emp.id,
                                                       "skill_id": org["linux"]["id"], "due_date": "2026-11-25"}).json()
    f.api("POST", "/work-items", lead, 409, json={"title": "patch servers", "assignee_id": emp.id})
    f.api("POST", "/work-items", lead, 403, json={"title": "Out of scope", "assignee_id": org["tester"].id})
    f.api("POST", f"/work-items/{w['id']}/progress", emp, 422, json={"status": "verified"})
    f.api("POST", f"/work-items/{w['id']}/progress", emp, 422, json={"status": "blocked"})
    f.api("POST", f"/work-items/{w['id']}/progress", emp, 200, json={"status": "in_progress", "progress": 40})
    for _ in range(3):  # repeated identical updates are ignored
        f.api("POST", f"/work-items/{w['id']}/progress", emp, 200, json={"status": "in_progress", "progress": 40})
    assert len(f.api("GET", f"/work-items/{w['id']}", emp, 200).json()["updates"]) == 1
    f.api("POST", f"/work-items/{w['id']}/submit", emp, 200, json={})
    f.api("POST", f"/work-items/{w['id']}/review", lead, 422, json={"decision": "verified"})  # quality required
    f.api("POST", f"/work-items/{w['id']}/review", emp, 403, json={"decision": "verified", "quality_rating": 5})
    out = f.api("POST", f"/work-items/{w['id']}/review", lead, 200, json={"decision": "verified", "quality_rating": 2}).json()
    assert out["status"] == "verified" and out["quality_rating"] == 2
    s = f.api("GET", f"/work-summary?user_id={emp.id}&month=2026-11", lead, 200).json()
    assert s["verified"] == 1 and s["average_quality"] == 2 and s["target_achievement_pct"] == 100
    ev = f.api("GET", f"/employees/{emp.id}/skills/{org['linux']['id']}/evidence", lead, 200).json()["evidence"]
    assert ev[0]["source_type"] == "work"


def test_rejected_work_returns_to_in_progress(f, admin, org):
    w = f.api("POST", "/work-items", org["lead"], 201, json={"title": "Write runbook", "assignee_id": org["emp"].id}).json()
    f.api("POST", f"/work-items/{w['id']}/submit", org["emp"], 200, json={})
    f.api("POST", f"/work-items/{w['id']}/review", org["lead"], 422, json={"decision": "rejected"})
    r = f.api("POST", f"/work-items/{w['id']}/review", org["lead"], 200, json={"decision": "rejected", "comment": "Missing rollback"}).json()
    assert r["status"] == "in_progress" and r["completed_at"] is None


def test_goals_progress_and_verification(f, admin, org):
    g = f.api("POST", "/goals", org["lead"], 201, json={"title": "Automate backups", "user_id": org["emp"].id, "target_value": 10,
                                                         "start_date": "2026-11-01", "due_date": "2026-11-30"}).json()
    f.api("POST", f"/goals/{g['id']}/updates", org["emp"], 200, json={"value": 8, "comment": "8 of 10 jobs", "submit": True})
    f.api("POST", f"/goals/{g['id']}/verify", org["emp"], 403, json={"achievement_pct": 100})
    v = f.api("POST", f"/goals/{g['id']}/verify", org["lead"], 200, json={"achievement_pct": 80, "comment": "Good"}).json()
    assert v["status"] == "verified" and v["verified_achievement"] == 80


# ---------------------------------------------------------------- performance

def test_weights_validation_and_na_renormalisation(f, admin, org):
    f.api("PUT", "/performance/weights", admin, 422, json={"weights": {"skills": 50, "work": 30}})
    f.api("PUT", "/performance/weights", admin, 200, json={"department_id": org["devops"]["id"],
                                                          "weights": {"skills": 40, "work": 30, "goals": 10, "assessments": 10, "learning": 10}})
    out = combine({"skills": {"score": 80}, "work": {"score": 60}, "goals": {"score": None}, "assessments": {"score": None},
                   "learning": {"score": None}}, {"skills": 30, "work": 30, "goals": 20, "assessments": 10, "learning": 10})
    rows = {r["component"]: r for r in out["rows"]}
    assert rows["goals"]["applicable"] is False and rows["goals"]["contribution"] == 0
    assert rows["skills"]["effective_weight"] == 50 and out["score"] == 70.0


def test_monthly_review_full_flow(f, admin, org, db):
    emp, lead = org["emp"], org["lead"]
    # Evidence in November: one verified task (quality 4), one goal at 80%.
    w = f.api("POST", "/work-items", lead, 201, json={"title": "Harden SSH", "assignee_id": emp.id, "due_date": "2026-11-24"}).json()
    f.api("POST", f"/work-items/{w['id']}/submit", emp, 200, json={})
    f.api("POST", f"/work-items/{w['id']}/review", lead, 200, json={"decision": "verified", "quality_rating": 4})
    g = f.api("POST", "/goals", lead, 201, json={"title": "Cost report", "user_id": emp.id, "start_date": "2026-11-01",
                                                  "due_date": "2026-11-28"}).json()
    f.api("POST", f"/goals/{g['id']}/verify", lead, 200, json={"achievement_pct": 80})
    cyc = f.api("POST", "/performance/cycles", admin, 201, json={
        "name": "November 2026", "period_month": "2026-11", "scope": "department", "department_id": org["devops"]["id"],
        "start_date": "2026-12-01", "end_date": "2026-12-10", "self_review_deadline": "2026-12-05"}).json()
    reviews = f.api("GET", f"/performance/cycles/{cyc['id']}/reviews", lead, 200).json()
    rid = next(r["id"] for r in reviews if r["user_id"] == emp.id)
    mine = f.api("GET", f"/performance/reviews/{rid}", emp, 200).json()
    assert mine["calculated_score"] is None and mine["manager_review"] is None  # hidden before publication
    comps = f.api("GET", f"/performance/reviews/{rid}", lead, 200).json()["components"]
    assert comps["work"]["applicable"] and comps["goals"]["score"] == 80
    assert comps["assessments"]["applicable"] is False  # no evidence => N/A, not zero
    f.api("PUT", f"/performance/reviews/{rid}/manager", lead, 200, json={"feedback": "x"})  # draft allowed
    f.api("PUT", f"/performance/reviews/{rid}/self", emp, 200, json={"achievements": "Hardened SSH", "submit": True})
    f.api("PUT", f"/performance/reviews/{rid}/self", emp, 409, json={"achievements": "edit after submit"})
    f.api("PUT", f"/performance/reviews/{rid}/manager", lead, 422,
          json={"component_scores": {"goals": 95}, "feedback": "Solid", "submit": True})  # change without explanation
    f.api("PUT", f"/performance/reviews/{rid}/manager", emp, 403, json={"feedback": "self-approve"})
    m = f.api("PUT", f"/performance/reviews/{rid}/manager", lead, 200, json={
        "component_scores": {"skills": 60}, "component_notes": {"skills": "Observed on-call performance"},
        "feedback": "Solid month", "submit": True}).json()
    calc = m["calculated_rating"]
    other = 5 if calc != 5 else 4
    f.api("POST", f"/performance/reviews/{rid}/approve", lead, 422, json={"final_rating": other})
    f.api("POST", f"/performance/reviews/{rid}/publish", lead, 409)
    f.api("POST", f"/performance/reviews/{rid}/approve", lead, 200, json={"final_rating": calc})
    f.api("POST", f"/performance/reviews/{rid}/publish", lead, 200)
    detail = f.api("GET", f"/performance/reviews/{rid}", emp, 200).json()
    assert detail["final_rating"] == calc and len(detail["breakdown"]) == 5
    assert round(sum(b["contribution"] for b in detail["breakdown"]), 2) == detail["final_score"]
    f.api("PUT", f"/performance/reviews/{rid}/manager", lead, 409, json={"feedback": "rewrite history"})
    # Dispute creates a separate record; original stays.
    d = f.api("POST", f"/performance/reviews/{rid}/disputes", emp, 201, json={"reason": "Goal target changed mid-month"}).json()
    f.api("POST", f"/performance/disputes/{d['id']}/resolve", lead, 200,
          json={"status": "upheld", "resolution_note": "Target was changed", "revised_rating": min(5, calc + 1)})
    again = f.api("GET", f"/performance/reviews/{rid}", emp, 200).json()
    assert again["final_rating"] == calc and again["disputes"][0]["revised_rating"] == min(5, calc + 1)
    events = [h.event for h in db.scalars(select(PerformanceRatingHistory).where(PerformanceRatingHistory.review_id == rid))]
    assert events == ["approved", "published", "dispute_upheld"]
    f.api("POST", f"/performance/reviews/{rid}/acknowledge", emp, 200)
    me = f.api("GET", "/dashboard/me", emp, 200).json()
    assert me["latest_review"] == {"final_rating": calc, "period_month": "2026-11"}


def test_development_completion_does_not_raise_proficiency(f, admin, org):
    plan = f.api("POST", "/development/plans", org["lead"], 201, json={"user_id": org["emp"].id, "title": "Linux depth"}).json()
    plan = f.api("POST", f"/development/plans/{plan['id']}/activities", org["lead"], 201, json={
        "skill_id": org["linux"]["id"], "activity_type": "learning", "title": "LFCS course", "target_level": 4,
        "milestones": ["Module 1", "Module 2"]}).json()
    act = plan["activities"][0]
    f.api("POST", f"/development/activities/{act['id']}/progress", org["emp"], 200, json={"status": "completed"})
    row = {x["skill"]: x for x in f.api("GET", f"/employees/{org['emp'].id}/skills", org["emp"], 200).json()}["Linux"]
    assert row["current_level"] is None and row["evidence_count"] == 1
    sugg = f.api("GET", f"/development/suggestions/{org['emp'].id}", org["lead"], 200).json()
    assert sugg[0]["skill"] in ("Linux", "AWS")


# ---------------------------------------------------------------- RBAC

def test_employee_access_is_limited(f, admin, org):
    emp, tester = org["emp"], org["tester"]
    f.api("GET", "/employees", emp, 403)
    f.api("GET", f"/employees/{tester.id}", emp, 403)
    f.api("GET", f"/employees/{tester.id}/skills", emp, 403)
    f.api("GET", "/audit-logs", emp, 403)
    f.api("GET", "/questions", emp, 403)
    f.api("GET", "/reports/employees", emp, 403)
    f.api("GET", "/email/settings", emp, 403)
    assert f.api("GET", "/work-items", emp, 200).json() == []
    f.api("GET", f"/employees/{emp.id}", emp, 200)


def test_team_lead_scope(f, admin, org):
    lead = org["lead"]
    names = [e["full_name"] for e in f.api("GET", "/employees", lead, 200).json()["items"]]
    assert names == ["Dev Employee"]
    f.api("GET", f"/employees/{org['tester'].id}/skills", lead, 403)
    rows = f.api("GET", "/reports/employees", lead, 200).json()["rows"]
    assert [r[1] for r in rows] == ["Dev Employee"]


def test_only_super_admin_grants_super_admin(f, admin, org):
    oa = f.user("orgadmin@test.local", roles=("org_admin",))
    f.api("PUT", f"/employees/{org['emp'].id}/roles", oa, 403, json=["super_admin"])
    f.api("PUT", f"/employees/{org['emp'].id}/roles", oa, 200, json=["team_lead"])
    f.api("PUT", "/roles/1/permissions", oa, 400, json=[])


# ---------------------------------------------------------------- registration & invitations

def test_self_registration_flow(f, admin, org, client, db):
    f.api("PUT", "/organization/settings", admin, 200, json={"require_registration_code": True, "registration_code": "ORBIT-26",
                                                                  "auto_approve_registrations": False})  # this organisation approves by hand
    from app.models import EmailProviderSettings  # e-mail verification is only asked for when mail can be sent
    db.add(EmailProviderSettings(host="smtp.test.local", port=587, sender_email="itap@test.local", is_enabled=True))
    db.commit()
    body = {"full_name": "New Person", "email": "new@test.local", "password": PASSWORD, "department_id": org["qa"]["id"]}
    assert client.post("/api/auth/register", json={**body, "registration_code": "wrong"}).status_code == 403
    assert client.post("/api/auth/register", json={**body, "registration_code": "ORBIT-26", "password": "weak"}).status_code == 422
    r = client.post("/api/auth/register", json={**body, "registration_code": "ORBIT-26"})
    assert r.status_code == 201 and r.json()["status"] == "pending_verification"
    assert client.post("/api/auth/register", json={**body, "registration_code": "ORBIT-26"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": body["email"], "password": PASSWORD}).status_code == 403
    # Verify e-mail using the raw token (simulate reading the e-mail by issuing a known token).
    from app.core.security import hash_token
    inv = db.scalar(select(EmployeeInvitation).where(EmployeeInvitation.purpose == "verify_email"))
    inv.token_hash = hash_token("known-token")
    db.commit()
    assert client.post("/api/auth/verify-email", json={"token": "known-token"}).json()["status"] == "pending_approval"
    reqs = f.api("GET", "/registrations", admin, 200).json()
    f.api("POST", f"/registrations/{reqs[0]['id']}/approve", admin, 200, json={})
    login = client.post("/api/auth/login", json={"email": body["email"], "password": PASSWORD})
    assert login.status_code == 200 and login.json()["me"]["roles"] == ["employee"]
    assert login.json()["me"]["department"] == "Testing / QA"


def test_admin_invite_and_activation(f, admin, org, client, db):
    e = f.api("POST", "/employees", admin, 201, json={"full_name": "Invited", "email": "inv@test.local",
                                                      "department_id": org["devops"]["id"]}).json()
    assert e["status"] == "invited"
    job = db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.to_email == "inv@test.local"))
    assert job.template_code == "invitation" and "token=" in job.context["link"]
    token = job.context["link"].split("token=")[1]
    assert "password" not in str(job.context).lower()
    assert client.post("/api/auth/activate", json={"token": token, "password": PASSWORD}).status_code == 200
    assert client.post("/api/auth/activate", json={"token": token, "password": PASSWORD}).status_code == 400  # single use
    assert client.post("/api/auth/login", json={"email": "inv@test.local", "password": PASSWORD}).status_code == 200


def test_employee_import_dry_run_and_commit(f, admin, org):
    csv_data = ("full_name,email,department,designation,roles\n"
                "Ann,ann@test.local,DevOps,DevOps Engineer,employee\n"
                "Bad,,Nowhere,,\n")
    r = f.api("POST", "/employees/import?dry_run=true", admin, 200, files={"file": ("e.csv", csv_data, "text/csv")}).json()
    assert r["valid"] == 1 and r["invalid"] == 1
    r = f.api("POST", "/employees/import?dry_run=false", admin, 200, files={"file": ("e.csv", csv_data, "text/csv")}).json()
    assert any(e["email"] == "ann@test.local" for e in f.api("GET", "/employees?q=ann", admin, 200).json()["items"])


# ---------------------------------------------------------------- question bank

def test_question_validation_duplicates_and_versioning(f, admin, org):
    q = f.question(admin, "What is S3?", ["Object storage", "Block storage"], [0], skill_id=org["aws"]["id"])
    f.api("POST", "/questions", admin, 409, json={"qtype": "single", "title": "what is  s3?", "options": [
        {"text": "Block storage", "is_correct": True}, {"text": "Object storage"}]})
    f.api("POST", "/questions", admin, 422, json={"qtype": "single", "title": "Two answers", "options": [
        {"text": "a", "is_correct": True}, {"text": "b", "is_correct": True}]})
    f.api("POST", "/questions", admin, 422, json={"qtype": "scenario", "title": "No scenario", "options": [
        {"text": "a", "is_correct": True}, {"text": "b"}]})
    upd = f.api("PUT", f"/questions/{q['id']}", admin, 200, json={"qtype": "single", "title": "What is Amazon S3?", "options": [
        {"text": "Object storage", "is_correct": True}, {"text": "Block storage"}]}).json()
    assert upd["id"] == q["id"]  # unused: edited in place


def test_question_import(f, admin, org):
    csv_data = ("type,title,skill,options,correct,difficulty\n"
                "single,Which port is SSH?,Linux,21|22|23,2,easy\n"
                "multiple,Pick AWS compute,AWS,EC2|Lambda|S3,A;B,medium\n"
                "single,Broken,Unknown skill,a|b,1,easy\n")
    r = f.api("POST", "/questions/import?dry_run=true", admin, 200, files={"file": ("q.csv", csv_data, "text/csv")}).json()
    assert r["valid"] == 2 and r["invalid"] == 1
    f.api("POST", "/questions/import?dry_run=false", admin, 422, files={"file": ("q.csv", csv_data, "text/csv")})
    assert f.api("GET", "/questions", admin, 200).json()["total"] == 0  # all-or-nothing


# ---------------------------------------------------------------- recurrence

def test_weekly_and_monthly_recurrence(db):
    d = scheduler.occurrence_dates("weekly", {"weekdays": [0, 3], "start_date": "2026-12-01"}, date(2026, 12, 1), date(2026, 12, 14))
    assert d == [date(2026, 12, 3), date(2026, 12, 7), date(2026, 12, 10), date(2026, 12, 14)]
    d = scheduler.occurrence_dates("monthly", {"nth_weekdays": [{"n": 1, "weekday": 0}, {"n": -1, "weekday": 4}],
                                               "start_date": "2026-12-01"}, date(2026, 12, 1), date(2027, 1, 31))
    assert d == [date(2026, 12, 7), date(2026, 12, 25), date(2027, 1, 4), date(2027, 1, 29)]
    d = scheduler.occurrence_dates("monthly", {"month_days": [-1, 15], "start_date": "2027-02-01",
                                               "excluded_dates": ["2027-02-15"]}, date(2027, 2, 1), date(2027, 2, 28))
    assert d == [date(2027, 2, 28)]


def test_recurring_schedule_generates_unique_instances(f, admin, org, db):
    clock.set_now(ist(2026, 12, 1, 9, 0))
    q = f.question(admin, "Ping uses which protocol?", ["ICMP", "TCP"], [0])
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Weekly DevOps", "settings": {
        "question_ids": [q["id"]], "duration_minutes": 10, "reminders_minutes": []},
        "targets": {"department_ids": [org["devops"]["id"]]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    s = f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json={"frequency": "weekly", "rule": {
        "weekdays": [4], "times": ["10:00", "16:00"], "window_minutes": 60, "start_date": "2026-12-01",
        "excluded_dates": ["2026-12-25"]}}).json()
    assert s["instances_created"] == 6  # Fridays Dec 4, 11, 18 within the 21-day horizon, two windows each
    sched = db.get(AssessmentSchedule, s["id"])
    for _ in range(3):
        scheduler.generate_for_schedule(db, sched)
    insts = list(db.scalars(select(AssessmentInstance).where(AssessmentInstance.schedule_id == s["id"])))
    keys = [i.occurrence_key for i in insts]
    assert len(keys) == len(set(keys)) == 6
    assert "2026-12-25T10:00" not in keys
    first = min(insts, key=lambda i: i.opens_at)
    assert clock.aware(first.opens_at) == ist(2026, 12, 4, 10, 0)
    # Each DevOps employee (lead + emp) assigned once per instance.
    mine = f.api("GET", "/my/assessments", org["emp"], 200).json()["items"]
    assert len(mine) == 6
    assert f.api("GET", "/my/assessments", org["tester"], 200).json()["items"] == []
    # Changing the schedule only replaces future unstarted instances.
    upd = f.api("PUT", f"/schedules/{s['id']}", admin, 200, json={"frequency": "weekly", "rule": {
        "weekdays": [4], "times": ["11:00"], "window_minutes": 30, "start_date": "2026-12-01"}}).json()
    assert upd["future_instances_replaced"] == 6


# ---------------------------------------------------------------- reports & audit

@pytest.mark.parametrize("fmt", ["json", "csv", "xlsx", "pdf"])
def test_report_exports(f, admin, org, fmt):
    r = f.api("GET", f"/reports/skills_matrix?format={fmt}", admin, 200)
    if fmt == "json":
        assert r.json()["columns"][0] == "Employee"
    else:
        assert len(r.content) > 50


def test_dashboards_use_real_records(f, admin, org):
    d = f.api("GET", "/dashboard/organization", admin, 200).json()
    assert d["total_employees"] == 4 and d["total_departments"] == 2 and d["average_assessment_pct"] is None
    me = f.api("GET", "/dashboard/me", org["emp"], 200).json()
    assert me["skills"]["required"] == 2


def test_audit_log_records_changes(f, admin, org, db):
    f.api("PUT", f"/departments/{org['qa']['id']}", admin, 200, json={"name": "QA"})
    a = db.scalar(select(AuditLog).where(AuditLog.action == "department.update").order_by(AuditLog.id.desc()))
    assert a.old_values["name"] == "Testing / QA" and a.new_values["name"] == "QA"
    assert db.scalar(select(func.count()).select_from(DepartmentMembership)) >= 0
