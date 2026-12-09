"""Automation Center (spec §11): job listing, queued manual runs, pause/resume, retries, permissions, report data."""
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.models import EmailNotificationJob, JobRun, Skill, SystemState
from app.modules.question_allocation import service as allocation
from app.modules.system import automation
from app.workers import jobs, worker

from .conftest import ist


def _job(out, name):
    return next(j for j in out["jobs"] if j["name"] == name)


def test_list_run_now_disable_and_history(f, admin, db, monkeypatch):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    out = f.api("GET", "/system/automation", admin, 200).json()
    names = [j["name"] for j in out["jobs"]]
    assert names == [n for n, _ in jobs.FAST_JOBS + jobs.SLOW_JOBS] and "publish_instances" in names
    j = _job(out, "send_emails")
    assert j["enabled"] and j["group"] == "fast" and j["description"] and j["retry"]["supported"]
    assert out["worker"]["healthy"] is False and j["next_expected_run"] is None and j["last_run_at"] is None

    worker.tick(db, slow=True)
    out = f.api("GET", "/system/automation", admin, 200).json()
    j = _job(out, "run_schedules")
    assert out["worker"]["healthy"] and j["last_run_at"] == clock.now().isoformat() and j["last_status"] == "ok"
    assert j["next_expected_run"] == (clock.now() + timedelta(seconds=60)).isoformat()

    # Run now is queued for the worker, then executed and logged as a manual run even when it processed nothing.
    r = f.api("POST", "/system/automation/jobs/purge_evidence/run", admin, 202).json()
    assert r["queued"] is True
    assert _job(f.api("GET", "/system/automation", admin, 200).json(), "purge_evidence")["pending_request"]["requested_by"] == admin.id
    assert not db.scalar(select(JobRun).where(JobRun.job == "purge_evidence"))
    res = worker.tick(db, slow=False)
    assert res["purge_evidence"] == 0
    run = db.scalar(select(JobRun).where(JobRun.job == "purge_evidence"))
    assert run.trigger == "manual" and run.requested_by == admin.id and run.status == "ok"
    assert db.get(SystemState, "automation.run_request.purge_evidence") is None
    hist = f.api("GET", "/system/automation/history?trigger=manual&page=1", admin, 200).json()
    assert hist["total"] == 1 and hist["items"][0]["requested_by_name"] == "Admin"
    f.api("POST", "/system/automation/jobs/nope/run", admin, 404)

    # Pause / resume: the schedule skips a disabled job.
    calls = []
    monkeypatch.setattr(jobs, "FAST_JOBS", jobs.FAST_JOBS + [("probe", lambda db: calls.append(1) or 1)])
    f.api("POST", "/system/automation/jobs/probe/enabled", admin, 200, json={"enabled": False})
    assert "probe" not in worker.tick(db, slow=False) and calls == []
    assert _job(f.api("GET", "/system/automation", admin, 200).json(), "probe")["enabled"] is False
    f.api("POST", "/system/automation/jobs/probe/enabled", admin, 200, json={"enabled": True})
    assert worker.tick(db, slow=False)["probe"] == 1 and calls == [1]

    # Failures show up with their reason.
    def broken(db):
        raise RuntimeError("relay down")
    monkeypatch.setattr(jobs, "FAST_JOBS", jobs.FAST_JOBS + [("broken", broken)])
    worker.tick(db, slow=False)
    b = _job(f.api("GET", "/system/automation", admin, 200).json(), "broken")
    assert b["last_status"] == "failed" and "relay down" in b["last_error"] and b["failures_24h"] == 1
    assert len(b["recent_failures"]) == 1
    rows = automation.automation_history(db, job="broken")
    assert len(rows) == 1 and rows[0]["status"] == "failed" and rows[0]["trigger"] == "schedule"


def test_retry_failed_emails_and_non_retryable(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    db.add(EmailNotificationJob(dedupe_key="x1", template_code="task_due", to_email="a@test.local", attempts=5,
                                max_attempts=5, send_after=clock.now() - timedelta(hours=1), status="failed"))
    db.commit()
    assert _job(f.api("GET", "/system/automation", admin, 200).json(), "send_emails")["retry"]["pending"] == 1
    out = f.api("POST", "/system/automation/jobs/send_emails/retry", admin, 200).json()
    assert out["retried"] == 1 and out["queued_run"] is True
    db.expire_all()
    job = db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.dedupe_key == "x1"))
    assert job.status == "queued" and job.max_attempts == 8
    assert db.get(SystemState, "automation.run_request.send_emails") is not None
    f.api("POST", "/system/automation/jobs/expire_attempts/retry", admin, 409)
    out = f.api("POST", "/system/automation/jobs/generate_module_questions/retry", admin, 200).json()
    assert out["queued_run"] is True


def test_retry_allocation_shortage_and_zero_overlap_report(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    sk = Skill(name="Cloud")
    db.add(sk)
    db.commit()
    people = [f.user(f"al{i}@test.local", f"Alloc {i}") for i in range(3)]
    ids = [f.question(admin, f"cloud item {i} gamma{i} delta{i}", ["A", "B"], [0], skill_id=sk.id)["id"] for i in range(4)]
    s = {"paper_mode": "unique", "blueprint": [{"skill_id": sk.id, "count": 2}], "reminders_minutes": []}
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Unique", "settings": s,
                                                        "targets": {"user_ids": [p.id for p in people[:2]]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    inst = f.schedule_once(admin, a["id"], "2026-12-08T10:00", 60)
    f.api("POST", f"/instances/{inst['id']}/assign", admin, 200, json={"user_ids": [people[2].id]})
    assert _job(f.api("GET", "/system/automation", admin, 200).json(), "run_schedules")["retry"]["pending"] == 1
    out = f.api("POST", "/system/automation/jobs/run_schedules/retry", admin, 200).json()
    assert out["still_short"] == [inst["id"]] and out["fixed"] == []
    for i in range(2):
        f.question(admin, f"cloud extra {i} eps{i} zeta{i}", ["A", "B"], [0], skill_id=sk.id)
    out = f.api("POST", "/system/automation/jobs/run_schedules/retry", admin, 200).json()
    assert out["fixed"] == [inst["id"]] and out["still_short"] == []
    rep = allocation.zero_overlap_report(db, inst["id"])
    assert rep["applicable"] and rep["summary"]["zero_overlap"] and rep["summary"]["papers"] == 3
    assert rep["summary"]["questions_allocated"] == 6 and rep["summary"]["missing_papers"] == 0
    assert "options" not in str(rep["papers"])
    assert [r["instance_id"] for r in allocation.zero_overlap_summary(db)] == [inst["id"]]
    assert ids  # pool used


def test_permissions(f, admin, db):
    reviewer = f.user("rev@test.local", roles=("exam_reviewer",))
    manager = f.user("am@test.local", roles=("assessment_manager",))
    orgadmin = f.user("oa@test.local", roles=("org_admin",))
    emp = f.user("plain@test.local")
    for u in (reviewer, manager, emp):
        f.api("GET", "/system/automation", u, 403)
        f.api("POST", "/system/automation/jobs/send_emails/run", u, 403)
        f.api("POST", "/system/automation/jobs/send_emails/retry", u, 403)
        f.api("POST", "/system/automation/jobs/send_emails/enabled", u, 403, json={"enabled": False})
    f.api("GET", "/system/automation", orgadmin, 200)
    f.api("GET", "/system/automation/history", orgadmin, 200)
    f.api("POST", "/system/automation/jobs/send_emails/run", orgadmin, 202)
