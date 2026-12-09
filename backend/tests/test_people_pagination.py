"""Server-side pagination of the people / organisation / skills / learning / operations lists
(docs/PAGINATION_STANDARD.md), plus the role-matrix lockdown (D-003)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import (AuditLog, Department, Designation, DesignationDepartment, EmailDeliveryLog, EmailNotificationJob,
                        EmployeeProfile, JobRun, Notification, Organization, RegistrationRequest, Skill, User)

ENVELOPE = {"items", "total", "page", "page_size", "total_pages"}


@pytest.fixture()
def people(f, admin, db):
    """210 employees split over two departments (Sales 140, Support 70) and a head of Support."""
    org_id = db.scalar(select(Organization.id))
    sales = Department(organization_id=org_id, name="Sales")
    support = Department(organization_id=org_id, name="Support")
    db.add_all([sales, support])
    db.commit()
    head = f.user("head@test.local", "Hana Head", roles=("department_head",), department_id=support.id)
    support.head_user_id = head.id
    users = []
    for i in range(210):
        u = User(organization_id=org_id, email=f"p{i:03d}@test.local", full_name=f"Person {i % 7} {i:03d}",
                 status="active" if i % 10 else "inactive", email_verified=True)
        db.add(u)
        users.append(u)
    db.flush()
    for i, u in enumerate(users):
        db.add(EmployeeProfile(user_id=u.id, department_id=sales.id if i % 3 else support.id,
                               employee_code=f"E{i:04d}"))
    db.commit()
    return {"sales": sales, "support": support, "head": head, "users": users}


def _all_pages(f, user, path, page_size=50, **params):
    ids, page, total = [], 1, None
    while True:
        q = "&".join(f"{k}={v}" for k, v in {**params, "page": page, "page_size": page_size}.items())
        body = f.api("GET", f"{path}?{q}", user, 200).json()
        assert ENVELOPE <= set(body)
        total = body["total"]
        if not body["items"]:
            break
        ids += [r["id"] for r in body["items"]]
        page += 1
    return ids, total


def test_employees_pages_cover_every_row_once(f, admin, people):
    for sort in (None, "name", "-name", "department", "-joined", "code", "status"):
        ids, total = _all_pages(f, admin, "/employees", **({"sort": sort} if sort else {}))
        assert total == 212  # 210 + admin + head
        assert len(ids) == len(set(ids)) == total, f"sort={sort} skipped or duplicated rows"


def test_employees_past_end_invalid_sort_and_filters(f, admin, people):
    body = f.api("GET", "/employees?page=99&page_size=25", admin, 200).json()
    assert body["items"] == [] and body["total"] == 212 and body["total_pages"] == 9
    default = [r["id"] for r in f.api("GET", "/employees?page=1&page_size=100", admin, 200).json()["items"]]
    bogus = [r["id"] for r in f.api("GET", "/employees?page=1&page_size=100&sort=drop_table", admin, 200).json()["items"]]
    assert bogus == default
    desc = f.api("GET", "/employees?page=1&page_size=5&sort=-code", admin, 200).json()["items"]
    assert [r["employee_code"] for r in desc] == ["E0209", "E0208", "E0207", "E0206", "E0205"]
    assert f.api("GET", "/employees?page_size=500", admin, 200).json()["page_size"] == 200  # clamped
    support = people["support"].id
    body = f.api("GET", f"/employees?page=1&department_id={support}&status=inactive", admin, 200).json()
    assert body["total"] == sum(1 for i in range(210) if i % 3 == 0 and i % 10 == 0)
    assert f.api("GET", "/employees?q=E0042", admin, 200).json()["total"] == 1
    assert f.api("GET", "/employees?q=%25", admin, 200).json()["total"] == 0  # LIKE wildcards are literal


def test_scoped_total_never_counts_out_of_scope_rows(f, people):
    head = people["head"]
    ids, total = _all_pages(f, head, "/employees", page_size=25)
    support_people = {u.id for i, u in enumerate(people["users"]) if i % 3 == 0}
    assert total == len(ids) == len(set(ids))
    assert support_people <= set(ids) <= support_people | {head.id}
    # Filtering by another department never reveals its size.
    assert f.api("GET", f"/employees?department_id={people['sales'].id}", head, 200).json()["total"] == 0


def test_departments_designations_and_skills_page(f, admin, db, people):
    org_id = db.scalar(select(Organization.id))
    for i in range(30):
        db.add(Department(organization_id=org_id, name=f"Dept {i:02d}", is_active=i % 5 != 0))
        d = Designation(organization_id=org_id, name=f"Title {i:02d}")
        db.add(d)
        db.flush()
        db.add(DesignationDepartment(designation_id=d.id, department_id=people["sales"].id))
        db.add(Skill(name=f"Skill {i:02d}", difficulty="hard" if i % 2 else "easy", target_proficiency=3))
    db.commit()
    assert isinstance(f.api("GET", "/departments", admin, 200).json(), list)  # pickers keep the array shape
    ids, total = _all_pages(f, admin, "/departments", page_size=10, status="all")
    assert total == 32 and len(set(ids)) == 32
    body = f.api("GET", "/departments?page=1&page_size=5&sort=-members", admin, 200).json()
    assert body["items"][0]["name"] == "Sales"
    assert f.api("GET", "/departments?page=1&status=inactive", admin, 200).json()["total"] == 6
    assert f.api("GET", "/departments?page=1&q=dept 0", admin, 200).json()["total"] == 8  # 2 of 10 inactive
    assert f.api("GET", "/departments?page=1&q=dept 0&status=all", admin, 200).json()["total"] == 10
    ids, total = _all_pages(f, admin, "/designations", page_size=7, department_id=people["sales"].id)
    assert total == 30 and len(set(ids)) == 30
    assert isinstance(f.api("GET", "/skills", admin, 200).json(), list)
    body = f.api("GET", "/skills?page=1&page_size=10&difficulty=hard&sort=-name", admin, 200).json()
    assert body["total"] == 15 and body["items"][0]["name"] == "Skill 29"


def test_registrations_page_and_scope(f, admin, db, people):
    org_id = db.scalar(select(Organization.id))
    for i in range(12):
        u = User(organization_id=org_id, email=f"r{i}@test.local", full_name=f"Applicant {i}", status="pending_approval",
                 email_verified=True)
        db.add(u)
        db.flush()
        db.add(RegistrationRequest(user_id=u.id, requested_department_id=people["sales"].id if i % 2 else people["support"].id,
                                   status="pending"))
    db.commit()
    assert len(f.api("GET", "/registrations", admin, 200).json()) == 12
    ids, total = _all_pages(f, admin, "/registrations", page_size=5)
    assert total == 12 and len(set(ids)) == 12
    assert f.api("GET", "/registrations?page=1&q=applicant 1", admin, 200).json()["total"] == 3  # 1, 10, 11


def test_operations_lists_page(f, admin, db):
    now = datetime.now(timezone.utc)
    for i in range(40):
        db.add(Notification(user_id=admin.id, category="system" if i % 2 else "task", title=f"Note {i}", at=now - timedelta(hours=i)))
        db.add(EmailNotificationJob(dedupe_key=f"k{i}", template_code="invitation" if i % 4 else "password_reset",
                                    to_email=f"user{i}@test.local", send_after=now, status="failed" if i % 5 == 0 else "sent"))
        db.add(JobRun(job="send_emails" if i % 2 else "run_schedules", started_at=now - timedelta(minutes=i),
                      finished_at=now, status="ok", processed=i))
        db.add(AuditLog(actor_id=admin.id, action=f"test.action{i % 3}", entity_type="thing", entity_id=str(i), at=now))
    db.commit()
    job = db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.dedupe_key == "k0"))
    for i in range(7):
        db.add(EmailDeliveryLog(job_id=job.id, attempt_no=i + 1, success=False, at=now + timedelta(seconds=i)))
    db.commit()

    n = f.api("GET", "/notifications?page=2&page_size=15&category=task", admin, 200).json()
    assert n["total"] == 20 and len(n["items"]) == 5 and "unread" in n
    assert f.api("GET", "/notifications?q=note 3", admin, 200).json()["items"]  # unpaged shape kept
    ids, total = _all_pages(f, admin, "/email/jobs", page_size=9, sort="to")
    assert total == 40 and len(set(ids)) == 40
    j = f.api("GET", "/email/jobs?page=1&template=password_reset&status=failed", admin, 200).json()
    assert j["total"] == 2 and "counts" in j
    logs = f.api("GET", f"/email/jobs/{job.id}/logs?page=2&page_size=5", admin, 200).json()
    assert logs["total"] == 7 and len(logs["items"]) == 2
    h = f.api("GET", "/system/automation/history?page=1&page_size=10&job=send_emails", admin, 200).json()
    assert h["total"] == 20 and len(h["items"]) == 10
    a = f.api("GET", "/audit-logs?page=1&page_size=10&q=action1&sort=-at", admin, 200).json()
    assert ENVELOPE <= set(a) and a["total"] == 13
    assert f.api("GET", "/audit-logs?page=50&page_size=10&q=action1", admin, 200).json()["items"] == []


def test_employee_cannot_list_other_peoples_lists(f, admin, people):
    emp = f.user("plain@test.local")
    f.api("GET", "/employees?page=1", emp, 403)
    f.api("GET", "/registrations?page=1", emp, 403)
    f.api("GET", "/audit-logs?page=1", emp, 403)
    f.api("GET", "/email/jobs?page=1", emp, 403)
    # Notifications are always the caller's own.
    assert f.api("GET", "/notifications?page=1", emp, 200).json()["total"] == 0


# ---------------------------------------------------------------- D-003 role matrix lockdown

def test_roles_and_permissions_are_admin_only(f, admin, db, people):
    emp = f.user("emp@test.local")
    head = people["head"]
    for u in (emp, head):
        f.api("GET", "/roles", u, 403)
        f.api("GET", "/roles/1", u, 403)
        f.api("GET", "/permissions", u, 403)
        f.api("GET", "/roles/options", u, 403)
    roles = f.api("GET", "/roles", admin, 200).json()
    assert roles and "permissions" in roles[0]
    assert "permissions" in f.api("GET", f"/roles/{roles[0]['id']}", admin, 200).json()
    assert f.api("GET", "/permissions", admin, 200).json()
    opts = f.api("GET", "/roles/options", admin, 200).json()
    assert opts and set(opts[0]) == {"id", "code", "name", "description"}
    hr = f.user("hr@test.local", roles=("org_admin",)) if _role_exists(db, "org_admin") else admin
    assert "permissions" not in f.api("GET", "/roles/options", hr, 200).json()[0]


def _role_exists(db, code):
    from app.models import Role
    return db.scalar(select(Role.id).where(Role.code == code)) is not None
