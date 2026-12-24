"""Cross-cutting API guarantees: no secrets in any GET response, one error shape, request ids, auth rate limits,
optional pagination, and the operations attention summary."""
import re
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core import clock
from app.core.crypto import encrypt_str
from app.main import app
from app.models import (AssessmentRule, AssessmentRun, ProctoringEvent, Assessment, Attempt, Campaign, Department, EmailNotificationJob, EmployeeGoal,
                        JobRun, MonthlyPerformanceReview, PerformanceReviewCycle, ProctoringRecording,
                        ProctoringSnapshot, Question, ReviewQueueItem, Role, Skill, WorkItem, WorkModule)
from app.modules.departments import service as departments_service
from app.modules.reports.service import REPORTS
from app.workers import jobs, worker

from .conftest import PASSWORD, ist, legacy_proposal
from .test_learning import _upload

FORBIDDEN_KEYS = {"password", "password_hash", "token_hash", "secret", "secret_key", "smtp_password",
                  "password_encrypted", "api_key", "anthropic_api_key", "storage_key", "session_token", "encryption_key"}
SMTP_PASSWORD = "Sm7pS3cretValue!"


def _walk(value, path="$"):
    """Yield (path, key, value) for every dict entry at any depth."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield path, k, v
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _walk(v, f"{path}[{i}]")


def _first(db, model, *where):
    return db.scalar(select(model.id).where(*where).order_by(model.id))


def _busy_organisation(f, admin, db) -> dict:
    """One real record of every kind, made through the API: people, skills, questions, a unique-paper proctored
    examination that was taken and flagged, learning material, work, a goal and a monthly review."""
    clock.set_now(ist(2026, 12, 7, 17, 0))
    dept = f.api("POST", "/departments", admin, 201, json={"name": "DevOps"}).json()
    skill = f.api("POST", "/skills", admin, 201, json={"name": "Linux", "department_requirements": [
        {"department_id": dept["id"], "required_level": 4}]}).json()
    lead = f.user("lead@test.local", "Lead", roles=("team_lead", "department_head"), department_id=dept["id"])
    f.api("PUT", f"/departments/{dept['id']}", admin, 200, json={"name": "DevOps", "head_user_id": lead.id})
    people = [f.user(f"person{i}@test.local", f"Person {i}", department_id=dept["id"], manager_id=lead.id) for i in range(2)]
    emp = people[0]
    for i in range(4):
        f.question(admin, f"Linux topic{i} alpha{i} beta{i}", ["A", "B", "C"], [0], skill_id=skill["id"])
    exam = f.api("POST", "/assessments", admin, 201, json={
        "name": "Unique proctored check", "mode": "proctored", "targets": {"user_ids": [p.id for p in people]},
        "settings": {"duration_minutes": 15, "paper_mode": "unique", "reminders_minutes": [],
                     "blueprint": [{"skill_id": skill["id"], "difficulty": "medium", "count": 2}]}}).json()
    f.api("POST", f"/assessments/{exam['id']}/publish", admin, 200)
    inst = f.schedule_once(admin, exam["id"], "2026-12-07T18:00", 60)
    module = f.api("POST", "/modules", admin, 201, json={"name": "Shell basics", "topics": ["Pipes"], "user_id": emp.id}).json()
    material = _upload(f, admin, module["id"], "notes.txt", b"Pipes connect the output of one command to the next.")
    f.api("POST", "/work-items", admin, 201, json={"title": "Patch servers", "assignee_id": emp.id})
    f.api("POST", "/goals", admin, 201, json={"title": "Learn Bash", "user_id": emp.id, "start_date": "2026-12-01", "due_date": "2026-12-31"})
    f.api("POST", "/performance/cycles", admin, 201, json={"name": "December", "period_month": "2026-12", "scope": "department",
          "department_id": dept["id"], "start_date": "2026-12-01", "end_date": "2026-12-31", "self_review_enabled": False})

    clock.set_now(ist(2026, 12, 7, 18, 0))
    f.api("POST", f"/exams/{inst['id']}/device-check", emp, 200, json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    started = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    aid, session = started["attempt"]["id"], {"X-Exam-Session": started["session_token"]}
    for q in started["questions"]:
        f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=session,
              json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][0]["id"]]})
    for i in range(4):  # often enough to open a review case
        clock.set_now(ist(2026, 12, 7, 18, 2 + i))
        event = f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 200, headers=session, json={"event_type": "tab_switch"}).json()
    f.api("POST", f"/attempts/{aid}/snapshots", emp, 201, headers=session, data={"event_id": event["event_id"], "capture_ok": "true"},
          files={"file": ("s.jpg", b"\xff\xd8\xff" + b"0" * 64, "image/jpeg")})
    f.api("POST", f"/attempts/{aid}/submit", emp, 200, headers=session)
    clock.set_now(ist(2026, 12, 7, 19, 30))
    db.expire_all()
    return {"user_id": emp.id, "instance_id": inst["id"], "material_id": material["id"]}


def test_get_endpoints_never_leak_secrets(f, admin, db):
    made = _busy_organisation(f, admin, db)
    f.api("PUT", "/email/settings", admin, 200, json={"host": "smtp.test.local", "port": 587, "username": "mailer",
                                                      "password": SMTP_PASSWORD, "sender_email": "noreply@test.local"})
    # A real job opening with a candidate, so the recruitment endpoints answer with real records.
    job = f.api("POST", "/recruitment/jobs", admin, 201, json={"title": "Hardening check", "skills": []}).json()
    f.api("POST", f"/recruitment/jobs/{job['id']}/candidates", admin, 200,
          json={"candidates": [{"full_name": "Sample Applicant", "email": "applicant@example.org"}]})
    application = f.api("GET", f"/recruitment/applications?job_id={job['id']}&page=1", admin, 200).json()["items"][0]
    campaign = Campaign(kind="recruitment", name="Sample", params={}, status="done", total=1, job_id=job["id"], secrets_enc=encrypt_str("[]"))
    db.add(campaign)
    db.commit()
    # A new employee with a resume, a candidate's resume, and a prepared examination.
    text = b"Asha Verma\nEmail: asha@example.org\nSkills: Linux\n"
    record = f.api("POST", "/onboarding/resumes", admin, 200, files={"files": ("asha.txt", text)}).json()["files"][0]["record_id"]
    resume = f.api("POST", f"/recruitment/jobs/{job['id']}/resumes", admin, 200, files={"files": ("ben.txt", text)}).json()["files"][0]["resume_id"]
    rule = AssessmentRule(organization_id=admin.organization_id, name="Sample", trigger="weekly", targets={"all_employees": True}, active_from=clock.now(),
                          config={"template": "technical", "skill_ids": [], "mode": "normal", "weekday": 0, "time": "10:00", "prepare_days": 1})
    db.add(rule)
    db.flush()
    run = AssessmentRun(rule_id=rule.id, period_key="week-1", status="needs_approval", opens_at=clock.now(), closes_at=clock.now())
    db.add(run)
    db.commit()
    ids = {
        "record_id": record, "resume_id": resume, "run_id": run.id,
        "job_id": job["id"], "app_id": application["id"],
        "desig_id": f.api("POST", "/designations", admin, 201, json={"name": "Hardening analyst"}).json()["id"],
        "user_id": made["user_id"], "dept_id": _first(db, Department), "skill_id": _first(db, Skill),
        "wid": _first(db, WorkItem), "gid": _first(db, EmployeeGoal), "qid": _first(db, Question),
        "mid": _first(db, WorkModule), "aid": _first(db, Assessment), "iid": made["instance_id"],
        "instance_id": made["instance_id"], "attempt_id": _first(db, Attempt, Attempt.status == "evaluated"),
        "rid": _first(db, MonthlyPerformanceReview), "cid": _first(db, PerformanceReviewCycle),
        "jid": _first(db, EmailNotificationJob), "snap_id": _first(db, ProctoringSnapshot),
        "rec_id": _first(db, ProctoringRecording) or 1,  # continuous recording no longer exists
        "material_id": made["material_id"],
        "item_id": _first(db, ReviewQueueItem), "role_id": _first(db, Role),
        # Exam integrity (modules.integrity): an incident, an assessment and a (deliberately invalid) signed link.
        "incident_id": _first(db, ProctoringEvent), "assessment_id": _first(db, Assessment), "token": "invalid.token",
        "campaign_id": campaign.id,
        "key": "technical",  # an exam template
    }
    paths = []
    for r in app.routes:
        if not isinstance(r, APIRoute) or "GET" not in r.methods:
            continue
        params = re.findall(r"{(\w+)}", r.path)
        if params == ["kind"]:
            paths += [(r.path.replace("{kind}", k), {"format": "json"}) for k in REPORTS]
            continue
        missing = [p for p in params if ids.get(p) is None]
        assert not missing, f"no sample id for {missing} in {r.path}"
        paths.append((re.sub(r"{(\w+)}", lambda m: str(ids[m.group(1)]), r.path), {}))
    assert len(paths) > 80
    checked = 0
    for path, query in paths:
        res = f.client.get(path, params=query, headers=f.headers(admin), follow_redirects=False)  # "/" → web app
        assert res.status_code < 500, f"GET {path} -> {res.status_code}: {res.text[:300]}"
        assert SMTP_PASSWORD not in res.text and "$2b$" not in res.text, f"GET {path} leaks a secret"
        if not res.headers.get("content-type", "").startswith("application/json"):
            continue
        for where, key, value in _walk(res.json()):
            assert key not in FORBIDDEN_KEYS, f"GET {path}: secret-looking key {where}.{key}"
            assert not (isinstance(value, str) and value.startswith("gAAAAA")), f"GET {path}: encrypted value at {where}.{key}"
        checked += 1
    assert checked > 80


# ---------------------------------------------------------------- error shape & request id

def test_error_shape_for_http_validation_and_unknown_routes(f, admin, client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404 and r.json() == {"detail": "Not Found", "code": "not_found"}
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json() == {"detail": "Not authenticated", "code": "not_authenticated"}
    r = client.post("/api/auth/login", json={"email": "not-an-email"})
    body = r.json()
    assert r.status_code == 422 and body["code"] == "validation_error"
    assert isinstance(body["detail"], list) and {e["loc"][-1] for e in body["detail"]} >= {"email", "password"}
    f.api("POST", "/departments", admin, 201, json={"name": "Ops"})
    r = f.api("POST", "/departments", admin, 409, json={"name": "Ops"})
    assert r.json() == {"detail": "A department with this name already exists", "code": "conflict"}
    emp = f.user("plain@test.local")
    r = f.api("GET", "/permissions", emp, 403)
    assert r.json() == {"detail": "You do not have permission for this action", "code": "forbidden"}


def test_integrity_errors_become_409_conflict(f, admin, monkeypatch):
    def boom(*a, **k):
        raise IntegrityError("INSERT ...", {}, Exception("duplicate key value violates unique constraint"))
    monkeypatch.setattr(departments_service, "list_departments", boom)
    r = f.api("GET", "/departments", admin, 409)
    assert r.json() == {"detail": "This change conflicts with existing data", "code": "conflict"}


def test_unhandled_errors_are_generic_500_with_request_id(f, admin, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("database password is hunter2")
    monkeypatch.setattr(departments_service, "list_departments", boom)
    r = f.api("GET", "/departments", admin, 500, headers={"X-Request-ID": "req-abc.123"})
    assert r.headers["x-request-id"] == "req-abc.123"
    assert r.json() == {"detail": "Internal server error", "code": "internal_error", "request_id": "req-abc.123"}
    assert "hunter2" not in r.text


def test_request_id_is_echoed_or_generated(client):
    r = client.get("/api/time", headers={"X-Request-ID": "trace-42"})
    assert r.headers["x-request-id"] == "trace-42"
    generated = client.get("/api/time").headers["x-request-id"]
    assert re.fullmatch(r"[0-9a-f]{32}", generated)
    # Unsafe ids are replaced, never echoed.
    assert client.get("/api/time", headers={"X-Request-ID": "bad id\twith spaces"}).headers["x-request-id"] != "bad id\twith spaces"


# ---------------------------------------------------------------- rate limiting

def test_auth_endpoints_are_rate_limited(f, client):
    f.user("victim@test.local")
    for _ in range(10):
        assert client.post("/api/auth/login", json={"email": "victim@test.local", "password": "WrongPassw0rd"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "victim@test.local", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["code"] == "rate_limited" and int(r.headers["retry-after"]) >= 1
    # Another account from the same client is counted separately.
    f.user("someone@test.local")
    assert client.post("/api/auth/login", json={"email": "someone@test.local", "password": PASSWORD}).status_code == 200
    for _ in range(10):
        client.post("/api/auth/forgot-password", json={"email": "victim@test.local"})
    assert client.post("/api/auth/forgot-password", json={"email": "victim@test.local"}).status_code == 429
    for _ in range(10):
        client.post("/api/auth/activate", json={"token": "nope", "password": PASSWORD})
    assert client.post("/api/auth/activate", json={"token": "nope", "password": PASSWORD}).json()["code"] == "rate_limited"


# ---------------------------------------------------------------- pagination

@pytest.mark.parametrize("path,unpaged_key", [
    ("/work-items", None), ("/goals", None), ("/modules", None), ("/instances", None), ("/review-queue", None),
    ("/notifications", "items"), ("/email/jobs", "items"),
])
def test_list_endpoints_page_only_when_asked(f, admin, db, path, unpaged_key):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    dept = Department(organization_id=admin.organization_id, name="Billing")
    db.add(dept)
    db.commit()
    emp = f.user("payee@test.local", department_id=dept.id)
    for i in range(3):
        f.api("POST", "/work-items", admin, 201, json={"title": f"Task {i}", "assignee_id": emp.id})
        f.api("POST", "/goals", admin, 201, json={"title": f"Goal {i}", "user_id": emp.id, "start_date": "2026-12-01",
                                                  "due_date": "2026-12-31"})
        f.api("POST", "/modules", admin, 201, json={"name": f"Module {i}", "topics": ["Invoices"], "user_id": emp.id})
    who = emp if path == "/notifications" else admin
    unpaged = f.api("GET", path, who, 200).json()
    items = unpaged[unpaged_key] if unpaged_key else unpaged
    assert isinstance(items, list)
    paged = f.api("GET", path, who, 200, params={"page": 1, "page_size": 2}).json()
    assert {"items", "total", "page", "page_size"} <= set(paged) and paged["page"] == 1 and paged["page_size"] == 2
    assert paged["total"] == len(items) and len(paged["items"]) == min(2, len(items))
    if path in ("/work-items", "/goals", "/modules", "/notifications"):
        assert paged["total"] >= 3 and (path == "/notifications" or paged["total"] == 3)
        second = f.api("GET", path, who, 200, params={"page": 2, "page_size": 2}).json()
        assert len(second["items"]) == min(2, paged["total"] - 2)
        assert {x["id"] for x in second["items"]}.isdisjoint({x["id"] for x in paged["items"]})
    f.api("GET", path, who, 422, params={"page": 1, "page_size": 201})


# ---------------------------------------------------------------- operations attention summary

def test_system_attention(f, admin, db, monkeypatch):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    emp = f.user("nobody@test.local")
    f.api("GET", "/system/attention", emp, 403)
    out = f.api("GET", "/system/attention", admin, 200).json()
    assert out["worker"] == {"last_seen": None, "healthy": False}
    assert out["failed_jobs"] == [] and out["allocation_shortages"] == []
    assert out["email"] == {"failed": 0, "queued_over_15min": 0}

    # Unique-paper session for three people with questions for only two: one paper is missing.
    qids = [f.question(admin, f"Unique question {i}", ["Yes", "No"], [0])["id"] for i in range(2)]
    cat_q = db.get(Question, qids[0])
    people = [f.user(f"u{i}@test.local") for i in range(3)]
    a = f.api("POST", "/assessments", admin, 201, json={
        "name": "Unique check", "settings": {"duration_minutes": 10, "paper_mode": "unique",
                                             "blueprint": [{"difficulty": cat_q.difficulty, "count": 1}],
                                             "reminders_minutes": []},
        "targets": {"user_ids": [p.id for p in people[:2]]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    inst = f.schedule_once(admin, a["id"], "2026-12-09T10:00", 60)
    f.api("POST", f"/instances/{inst['id']}/assign", admin, 200, json={"user_ids": [people[2].id]})
    # A module awaiting approval with draft questions, an overdue queued e-mail and a failed one.
    legacy_proposal(db, emp, "My area", ["Stuff"])
    db.add_all([EmailNotificationJob(dedupe_key="k1", template_code="task_due", to_email="a@test.local",
                                     send_after=clock.now() - timedelta(minutes=30), status="queued"),
                EmailNotificationJob(dedupe_key="k2", template_code="task_due", to_email="a@test.local",
                                     send_after=clock.now() - timedelta(hours=2), status="failed")])
    db.commit()

    def failing(db):
        raise RuntimeError("smtp relay down")
    monkeypatch.setattr(jobs, "FAST_JOBS", jobs.FAST_JOBS + [("broken_job", failing)])
    result = worker.tick(db, slow=False)
    assert result["broken_job"] is None and result["expire_attempts"] == 0

    out = f.api("GET", "/system/attention", admin, 200).json()
    assert out["worker"]["healthy"] is True and out["worker"]["last_seen"] == clock.now().isoformat()
    assert [j["job"] for j in out["failed_jobs"]] == ["broken_job"] and "smtp relay down" in out["failed_jobs"][0]["error"]
    assert out["email"] == {"failed": 1, "queued_over_15min": 1}
    assert out["modules_pending"] == 1
    short = out["allocation_shortages"]
    assert len(short) == 1 and short[0]["instance_id"] == inst["id"] and short[0]["user_ids"] == [people[2].id]
    assert out["evaluation_pending"] == 0 and out["review_queue_open"] == 0 and out["disputes_open"] == 0
    # Successful no-op job runs are not logged; failures always are.
    assert [r.job for r in db.scalars(select(JobRun))] == ["broken_job"]

    # The heartbeat goes stale when the worker stops.
    clock.set_now(clock.now() + timedelta(minutes=10))
    assert f.api("GET", "/system/attention", admin, 200).json()["worker"]["healthy"] is False
