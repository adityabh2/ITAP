"""Deleting a person (option A): the account is gone and personal data wiped; results, answers and audit stay,
shown as "Deleted user #id"."""
from sqlalchemy import select

from app.models import Attempt, EvaluationResult, ModuleAssignment, User
from app.services.scheduler import eligible_user_ids

from app.core import clock

from .conftest import PASSWORD, ist


def _delete(f, actor, u, expect=200, name=None):
    return f.api("DELETE", f"/employees/{u.id}", actor, expect, json={"confirm_name": name or u.full_name})


def _sit(f, admin, user):
    clock.set_now(ist(2026, 12, 14, 9, 0))  # the session below opens at 10:00 that day: never depend on today's date
    q = f.question(admin, "Two plus two", ["4", "5"], [0])
    a = f.assessment(admin, [q["id"]], [user.id])
    inst = f.schedule_once(admin, a["id"], "2026-12-14T10:00", 120)
    f.api("POST", f"/instances/{inst['id']}/start-now", admin, 200)
    att = f.api("POST", f"/exams/{inst['id']}/start", user, 200).json()
    return att


def test_admin_deletes_user_and_records_stay(f, admin, db):
    emp = f.user("gone@test.local", "Gina Gone")
    _sit(f, admin, emp)
    out = _delete(f, admin, emp).json()
    assert out["status"] == "deleted" and out["name"] == f"Deleted user #{emp.id}"
    db.expire_all()
    u = db.get(User, emp.id)
    assert u.status == "deleted" and u.full_name == f"Deleted user #{emp.id}"
    assert u.email == f"deleted-{emp.id}@deleted.invalid" and u.password_hash is None
    assert db.scalar(select(Attempt.id).where(Attempt.user_id == emp.id)) is not None
    detail = f.api("GET", f"/employees/{emp.id}", admin, 200).json()
    assert detail["full_name"] == f"Deleted user #{emp.id}"
    _ = EvaluationResult  # results are kept by construction: no rows are deleted


def test_deleted_user_cannot_sign_in_or_use_old_token(f, admin, db, client):
    emp = f.user("gone@test.local", "Gina Gone")
    headers = f.headers(emp)
    _delete(f, admin, emp)
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    r = client.post("/api/auth/login", json={"email": "gone@test.local", "password": PASSWORD})
    assert r.status_code in (400, 401)


def test_cannot_delete_self_or_last_super_admin(f, admin, db):
    _delete(f, admin, admin, 400)
    other = f.user("org@test.local", "Orla Admin", roles=("org_admin",))
    _delete(f, other, admin, 400)  # the only Super Administrator


def test_wrong_confirm_name_refused(f, admin, db):
    emp = f.user("gone@test.local", "Gina Gone")
    _delete(f, admin, emp, 422, name="Someone Else")


def test_delete_needs_permission(f, admin, db):
    emp = f.user("gone@test.local", "Gina Gone")
    lead = f.user("lead@test.local", "Lena Lead", roles=("department_head",))
    _delete(f, lead, emp, 403)
    org_admin = f.user("org@test.local", "Orla Admin", roles=("org_admin",))
    _delete(f, org_admin, emp, 200)


def test_deleted_hidden_from_directory_and_audiences(f, admin, db):
    emp = f.user("gone@test.local", "Gina Gone")
    owner = f.user("own@test.local", "Owen Owner")
    m = f.api("POST", "/modules", admin, 201, json={"name": "Refunds", "topics": ["General"], "user_id": owner.id}).json()
    f.api("POST", f"/modules/{m['id']}/assignments", admin, 201, json={"target_type": "user", "target_ids": [emp.id]})
    _delete(f, admin, emp)
    page = f.api("GET", "/employees?page_size=100", admin, 200).json()
    assert emp.id not in [x["id"] for x in page["items"]]
    assert emp.id not in eligible_user_ids(db, {"user_ids": [emp.id]})
    a = db.scalar(select(ModuleAssignment).where(ModuleAssignment.target_type == "user",
                                                 ModuleAssignment.target_id == emp.id))
    assert a.removed_at is not None


def test_email_reusable_after_delete(f, admin, db):
    emp = f.user("gone@test.local", "Gina Gone")
    _delete(f, admin, emp)
    f.api("POST", "/employees", admin, 201, json={"full_name": "Gina Again", "email": "gone@test.local"})


def test_deleted_user_cannot_be_reactivated_or_edited(f, admin, db):
    """I4: a deleted person stays deleted."""
    emp = f.user("gone@test.local", "Gina Gone")
    _delete(f, admin, emp)
    for action in ("reactivate", "deactivate", "resend-invite", "reset-access"):
        f.api("POST", f"/employees/{emp.id}/{action}", admin, 409)
    f.api("PUT", f"/employees/{emp.id}", admin, 409, json={"full_name": "Back Again"})
    db.expire_all()
    assert db.get(User, emp.id).status == "deleted"


def test_deletion_cancels_queued_emails_and_scrubs_audit(f, admin, db):
    """I5: no mail goes to the old address and the audit log no longer shows the old name or e-mail."""
    from datetime import timedelta

    from app.core import clock
    from app.models import AuditLog, EmailNotificationJob
    emp = f.user("gone@test.local", "Gina Gone")
    f.api("PUT", f"/employees/{emp.id}", admin, 200, json={"full_name": "Gina Gone"})
    db.add(EmailNotificationJob(dedupe_key=f"t:{emp.id}", template_code="exam_reminder", to_email="gone@test.local",
                                user_id=emp.id, context={"name": "Gina Gone"},
                                send_after=clock.now() + timedelta(hours=1), status="queued"))
    db.commit()
    _delete(f, admin, emp)
    db.expire_all()
    job = db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.user_id == emp.id))
    assert job.status == "cancelled" and "gone@test.local" not in job.to_email and "Gina" not in str(job.context)
    for row in db.scalars(select(AuditLog).where(AuditLog.entity_type == "user", AuditLog.entity_id == str(emp.id))):
        text = f"{row.old_values} {row.new_values}"
        assert "Gina" not in text and "gone@test.local" not in text


DASHBOARD_PATHS = ["/organization/setup-status", "/organization/structure", "/organization/structure?include_inactive=true",
                   "/dashboard/organization", "/dashboard/overview", "/dashboard/kpis", "/dashboard/analytics",
                   "/dashboard/performance", "/dashboard/departments/comparison"]


def _without_clock(v):
    """The same payload minus the fields that only say when it was produced."""
    if isinstance(v, dict):
        return {k: _without_clock(x) for k, x in v.items() if k not in ("generated_at", "start", "end")}
    return [_without_clock(x) for x in v] if isinstance(v, list) else v


def test_a_deleted_person_is_not_counted_or_listed_on_dashboards(f, admin, db):
    """Reported from the live site: after deleting a person the dashboard still showed them."""
    f.user("stays@test.local", "Sam Stays")
    before = {p: _without_clock(f.api("GET", p, admin, 200).json()) for p in DASHBOARD_PATHS}
    emp = f.user("gone@test.local", "Gina Gone")
    _delete(f, admin, emp)
    for p in DASHBOARD_PATHS:
        r = f.api("GET", p, admin, 200)
        assert f"Deleted user #{emp.id}" not in r.text, p
        assert _without_clock(r.json()) == before[p], p  # the same people and counts as before the person existed
