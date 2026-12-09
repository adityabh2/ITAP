"""Organisation setup: profile fields, department codes / hierarchy, leadership, circular reporting, import dry run,
invitations, setup status, organisation structure and moving employees (migration 0010)."""
import pytest
from sqlalchemy import select

from app.models import (Assessment, AuditLog, Department, DepartmentMembership, EmployeeInvitation, Organization, User)


def _dept(f, admin, name, code=None, parent_id=None, expect=201, **kw):
    body = {"name": name, **({"code": code} if code is not None else {}),
            **({"parent_id": parent_id} if parent_id is not None else {}), **kw}
    return f.api("POST", "/departments", admin, expect, json=body).json()


def _csv(*rows):
    head = "full_name,email,employee_code,department,designation,manager_email,joining_date,roles"
    return ("\n".join([head, *rows]) + "\n").encode()


def _import(f, user, data, dry_run=True, expect=200):
    return f.api("POST", f"/employees/import?dry_run={'true' if dry_run else 'false'}", user, expect,
                 files={"file": ("people.csv", data, "text/csv")}).json()


# ---------------------------------------------------------------- organisation profile

def test_org_profile_fields_partial_update_and_validation(f, admin, db):
    body = {"name": "Acme Ltd", "date_format": "DD/MM/YYYY", "time_format": "24h", "working_days": [5, 1, 2, 3, 4, 4],
            "contact_email": "HR@Acme.example", "contact_phone": " +91 98 ", "website": "acme.example",
            "address": "1 Main Street"}
    org = f.api("PUT", "/organization", admin, 200, json=body).json()
    assert org["working_days"] == [1, 2, 3, 4, 5]
    assert org["contact_email"] == "hr@acme.example" and org["website"] == "https://acme.example"
    assert org["contact_phone"] == "+91 98"
    # A partial update keeps everything else; null clears an optional field.
    org = f.api("PUT", "/organization", admin, 200, json={"address": None}).json()
    assert org["address"] is None and org["name"] == "Acme Ltd" and org["time_format"] == "24h"
    f.api("PUT", "/organization", admin, 422, json={"working_days": [0, 8]})
    f.api("PUT", "/organization", admin, 422, json={"working_days": []})
    f.api("PUT", "/organization", admin, 422, json={"timezone": "Mars/Base"})
    f.api("PUT", "/organization", admin, 422, json={"name": "  "})
    f.api("PUT", "/organization", admin, 422, json={"date_format": "D/M"})
    f.api("PUT", "/organization", admin, 422, json={"contact_email": "not-an-email"})
    emp = f.user("emp@test.local")
    f.api("PUT", "/organization", emp, 403, json={"name": "Hijack"})
    assert db.scalar(select(AuditLog).where(AuditLog.action == "organization.update"))


# ---------------------------------------------------------------- departments

def test_department_duplicates_codes_and_parent_cycles(f, admin):
    eng = _dept(f, admin, "Engineering", code="eng")
    assert eng["code"] == "ENG"
    _dept(f, admin, "engineering ", expect=409)  # same name, case-insensitive
    _dept(f, admin, "Platform", code="Eng", expect=409)  # same code, case-insensitive
    plat = _dept(f, admin, "Platform", code="PLT", parent_id=eng["id"])
    assert plat["parent_id"] == eng["id"] and plat["parent_name"] == "Engineering"
    infra = _dept(f, admin, "Infra", parent_id=plat["id"])
    _dept(f, admin, "Ghost", parent_id=99999, expect=422)
    # Engineering under its own grandchild, or under itself -> 422.
    f.api("PUT", f"/departments/{eng['id']}", admin, 422, json={"name": "Engineering", "parent_id": infra["id"]})
    f.api("PUT", f"/departments/{eng['id']}", admin, 422, json={"name": "Engineering", "parent_id": eng["id"]})
    f.api("PUT", f"/departments/{plat['id']}", admin, 409, json={"name": "Platform", "code": "eng"})
    # A client that does not send code / parent_id leaves them unchanged.
    out = f.api("PUT", f"/departments/{plat['id']}", admin, 200, json={"name": "Platform team"}).json()
    assert out["code"] == "PLT" and out["parent_id"] == eng["id"]
    out = f.api("PUT", f"/departments/{plat['id']}", admin, 200, json={"name": "Platform team", "parent_id": None, "code": ""}).json()
    assert out["code"] is None and out["parent_id"] is None
    # Search finds a department by code; deactivate / reactivate still works.
    assert [d["name"] for d in f.api("GET", "/departments?q=eng", admin, 200).json()] == ["Engineering"]
    assert f.api("POST", f"/departments/{infra['id']}/deactivate", admin, 200).json()["is_active"] is False
    assert f.api("POST", f"/departments/{infra['id']}/activate", admin, 200).json()["is_active"] is True


def test_department_leadership_endpoint(f, admin):
    d = _dept(f, admin, "Sales", description="Field sales", work_categories=["Calls"])
    lead = f.user("lead@test.local", "Lena Lead")
    mgr = f.user("mgr@test.local", "Max Manager")
    out = f.api("PUT", f"/departments/{d['id']}/leadership", admin, 200,
                json={"head_user_id": lead.id, "manager_user_id": mgr.id}).json()
    assert out["head_name"] == "Lena Lead" and out["manager_name"] == "Max Manager"
    assert out["description"] == "Field sales" and out["work_categories"] == ["Calls"]  # rest untouched
    out = f.api("PUT", f"/departments/{d['id']}/leadership", admin, 200, json={"manager_user_id": None}).json()
    assert out["head_user_id"] == lead.id and out["manager_user_id"] is None  # head kept (not sent)
    f.api("PUT", f"/departments/{d['id']}/leadership", admin, 422, json={"head_user_id": 99999})
    f.api("POST", f"/employees/{mgr.id}/deactivate", admin, 200)
    f.api("PUT", f"/departments/{d['id']}/leadership", admin, 422, json={"manager_user_id": mgr.id})
    head = f.user("head@test.local", roles=("department_head",))
    f.api("PUT", f"/departments/{d['id']}/leadership", head, 403, json={"head_user_id": head.id})


def test_designation_codes(f, admin):
    d = f.api("POST", "/designations", admin, 201, json={"name": "Engineer", "code": "se1"}).json()
    assert d["code"] == "SE1"
    f.api("POST", "/designations", admin, 409, json={"name": "Senior Engineer", "code": "SE1"})
    f.api("POST", "/designations", admin, 409, json={"name": "engineer"})
    out = f.api("PUT", f"/designations/{d['id']}", admin, 200, json={"name": "Software Engineer"}).json()
    assert out["code"] == "SE1"


# ---------------------------------------------------------------- reporting lines

def test_circular_reporting_is_rejected(f, admin):
    a = f.user("a@test.local", "Ann")
    b = f.user("b@test.local", "Ben", manager_id=a.id)
    c = f.user("c@test.local", "Cat", manager_id=b.id)
    r = f.api("PUT", f"/employees/{a.id}", admin, 422, json={"manager_id": c.id})
    assert "Circular reporting line" in r.json()["detail"]
    f.api("PUT", f"/employees/{a.id}", admin, 422, json={"manager_id": a.id})
    f.api("PUT", f"/employees/{a.id}", admin, 422, json={"manager_id": 99999})
    f.api("PUT", f"/employees/{c.id}", admin, 200, json={"manager_id": a.id})  # skip-level is fine
    f.api("POST", "/employees", admin, 201, json={"full_name": "New", "email": "new@test.local", "manager_id": c.id})


# ---------------------------------------------------------------- bulk import

def test_import_dry_run_reports_every_problem_and_writes_nothing(f, admin, db):
    sales = _dept(f, admin, "Sales", code="SAL")
    f.user("taken@test.local")
    f.api("POST", "/employees", admin, 201, json={"full_name": "Coded", "email": "coded@test.local", "employee_code": "E-1"})
    data = _csv(
        "Boss One,boss@test.local,B-1,sal,,,2026-01-05,employee;team_lead",   # dept by code, role by code
        "Rep One,rep@test.local,R-1,Sales,,boss@test.local,2026-02-01,",      # manager is a row in the file
        "Dup Mail,rep@test.local,R-2,Sales,,,,",                              # duplicate e-mail in file
        "Taken,taken@test.local,,,,,,",                                       # e-mail already registered
        "Code Clash,cc@test.local,E-1,,,,,",                                  # employee code in use
        "Bad Dept,bd@test.local,,Marketing,Wizard,,,",                        # unknown department / designation
        "Bad Date,bdate@test.local,,,,,05/01/2026,",                          # bad date
        "Bad Role,brole@test.local,,,,,,emperor",                             # unknown role
        "Loop A,la@test.local,,,,lb@test.local,,",                            # circular manager in file
        "Loop B,lb@test.local,,,,la@test.local,,",
        "Ghost Mgr,gm@test.local,,,,nobody@test.local,,",                     # unknown manager
        "Self,self@test.local,,,,self@test.local,,",                          # reports to self
        ",noname@test.local,,,,,,",                                           # missing name
    )
    users_before = db.query(User).count()
    out = _import(f, admin, data)
    assert out["dry_run"] is True and out["total"] == 13 and out["valid"] == 2 and out["invalid"] == 11
    by_row = {r["row"]: r for r in out["rows"]}
    assert by_row[2]["status"] == "ready" and by_row[2]["department"] == "Sales" and "team_lead" in by_row[2]["roles"]
    assert by_row[3]["status"] == "ready"
    msgs = {r["row"]: " | ".join(r["errors"]) for r in out["rows"]}
    assert "duplicate e-mail in file" in msgs[4]
    assert "already has an account" in msgs[5]
    assert "already in use" in msgs[6]
    assert "unknown department" in msgs[7] and "unknown designation" in msgs[7]
    assert "YYYY-MM-DD" in msgs[8]
    assert "unknown role" in msgs[9]
    assert "circular reporting line" in msgs[10] and "circular reporting line" in msgs[11]
    assert "neither an existing user" in msgs[12]
    assert "cannot report to themselves" in msgs[13]
    assert "full_name is required" in msgs[14]
    assert db.query(User).count() == users_before  # dry run wrote nothing

    out = _import(f, admin, data, dry_run=False)
    assert out["created"] == 2 and out["failed"] == 0 and out["invalid"] == 11
    boss = db.scalar(select(User).where(User.email == "boss@test.local"))
    rep = f.api("GET", f"/employees/{db.scalar(select(User.id).where(User.email == 'rep@test.local'))}", admin, 200).json()
    assert rep["manager_id"] == boss.id and rep["department_id"] == sales["id"] and rep["account_state"] == "invited"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "employee.import"))


def test_import_template_and_permissions(f, admin):
    _dept(f, admin, "Finance")
    r = f.api("GET", "/employees/import/template", admin, 200)
    assert r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0] == "full_name,email,employee_code,department,designation,manager_email,joining_date,roles"
    assert "Finance" in lines[1]
    emp = f.user("emp@test.local")
    f.api("GET", "/employees/import/template", emp, 403)
    _import(f, emp, _csv("X,x@test.local,,,,,,"), expect=403)
    f.api("POST", "/employees/import", admin, 422, files={"file": ("bad.csv", b"name;mail\nx;y\n", "text/csv")})


# ---------------------------------------------------------------- invitations

def test_invitation_resend_cancel_and_states(f, admin, db):
    out = f.api("POST", "/employees", admin, 201, json={"full_name": "Ivy", "email": "ivy@test.local"}).json()
    assert out["account_state"] == "invited" and out["invitation"]["open"] is True
    r = f.api("POST", "/employees", admin, 409, json={"full_name": "Ivy again", "email": "IVY@test.local"})
    assert "already been invited" in r.json()["detail"]
    st = f.api("POST", f"/employees/{out['id']}/cancel-invite", admin, 200).json()
    assert st["status"] == "invited" and st["account_state"] == "pending_activation"
    assert not db.scalar(select(EmployeeInvitation).where(EmployeeInvitation.user_id == out["id"],
                                                          EmployeeInvitation.used_at.is_(None)))
    f.api("POST", f"/employees/{out['id']}/cancel-invite", admin, 400)  # nothing open any more
    listed = f.api("GET", "/employees?q=ivy", admin, 200).json()["items"][0]
    assert listed["account_state"] == "pending_activation"
    assert f.api("POST", f"/employees/{out['id']}/resend-invite", admin, 200).json()["account_state"] == "invited"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "employee.cancel-invite"))
    active = f.user("act@test.local")
    f.api("POST", f"/employees/{active.id}/resend-invite", admin, 400)
    f.api("POST", f"/employees/{active.id}/cancel-invite", admin, 400)
    assert f.api("POST", f"/employees/{active.id}/deactivate", admin, 200).json()["account_state"] == "deactivated"
    assert f.api("POST", f"/employees/{active.id}/reactivate", admin, 200).json()["account_state"] == "active"
    # No invitation sent -> pending activation.
    quiet = f.api("POST", "/employees", admin, 201, json={"full_name": "Q", "email": "q@test.local", "send_invite": False}).json()
    assert quiet["account_state"] == "pending_activation"
    head = f.user("head@test.local", roles=("department_head",))
    f.api("POST", f"/employees/{out['id']}/cancel-invite", head, 403)


# ---------------------------------------------------------------- setup status

def test_setup_status_is_derived_from_data(f, admin, db):
    st = f.api("GET", "/organization/setup-status", admin, 200).json()
    assert st["steps"] == {"profile": False, "departments": False, "designations": False, "leadership": False,
                           "employees": False, "roles": False, "review": False}
    assert st["complete"] == 0 and st["total"] == 6
    f.api("POST", "/organization/setup-complete", admin, 422)  # needs a department
    f.api("PUT", "/organization", admin, 200, json={"name": "Acme"})
    d = _dept(f, admin, "Ops")
    f.api("POST", "/designations", admin, 201, json={"name": "Analyst", "department_ids": [d["id"]]})
    head = f.user("head@test.local", roles=("department_head",), department_id=d["id"])
    f.user("e1@test.local", department_id=d["id"])
    st = f.api("GET", "/organization/setup-status", admin, 200).json()
    assert st["steps"]["leadership"] is False and st["departments_without_head"][0]["name"] == "Ops"
    assert any(w["step"] == "leadership" for w in st["warnings"])
    f.api("PUT", f"/departments/{d['id']}/leadership", admin, 200, json={"head_user_id": head.id})
    st = f.api("GET", "/organization/setup-status", admin, 200).json()
    assert {k for k, v in st["steps"].items() if v} == {"profile", "departments", "designations", "leadership",
                                                        "employees", "roles"}
    assert st["counts"]["departments"] == 1 and st["counts"]["heads"] == 1
    assert {r["code"]: r["count"] for r in st["roles"]}["department_head"] == 1
    st = f.api("POST", "/organization/setup-complete", admin, 200).json()
    assert st["steps"]["review"] is True and st["organization"]["setup_completed_at"]
    assert db.scalar(select(Organization.setup_completed_at))
    assert db.scalar(select(AuditLog).where(AuditLog.action == "organization.setup_complete"))
    for who in (head, f.user("emp@test.local"), f.user("rev@test.local", roles=("exam_reviewer",))):
        f.api("GET", "/organization/setup-status", who, 403)
        f.api("POST", "/organization/setup-complete", who, 403)


# ---------------------------------------------------------------- organisation structure

@pytest.fixture()
def org_tree(f, admin):
    eng = _dept(f, admin, "Engineering", code="ENG")
    web = _dept(f, admin, "Web", parent_id=eng["id"])
    sales = _dept(f, admin, "Sales")
    head = f.user("head@test.local", "Hana Head", roles=("department_head",), department_id=eng["id"])
    lead = f.user("lead@test.local", "Leo Lead", roles=("team_lead",), department_id=web["id"], manager_id=head.id)
    dev = f.user("dev@test.local", "Dev One", department_id=web["id"], manager_id=lead.id)
    rep = f.user("rep@test.local", "Rep One", department_id=sales["id"])
    f.api("PUT", f"/departments/{eng['id']}/leadership", admin, 200, json={"head_user_id": head.id})
    return {"eng": eng, "web": web, "sales": sales, "head": head, "lead": lead, "dev": dev, "rep": rep}


def test_structure_scopes(f, admin, org_tree):
    t = org_tree
    s = f.api("GET", "/organization/structure", admin, 200).json()
    assert s["scope"] == "organization"
    by = {d["name"]: d for d in s["departments"]}
    assert by["Web"]["parent_id"] == t["eng"]["id"] and by["Engineering"]["head"]["full_name"] == "Hana Head"
    assert {m["full_name"] for m in by["Web"]["members"]} == {"Leo Lead", "Dev One"}
    assert next(m for m in by["Web"]["members"] if m["full_name"] == "Dev One")["manager_id"] == t["lead"].id
    assert any(m["id"] == admin.id for m in s["unassigned"])
    # The department head sees Engineering and their reports' department, never Sales.
    hs = f.api("GET", "/organization/structure", t["head"], 200).json()
    assert hs["scope"] == "team"
    names = {d["name"] for d in hs["departments"]}
    assert "Sales" not in names and "Engineering" in names
    assert all(m["id"] != t["rep"].id for d in hs["departments"] for m in d["members"])
    # Reviewers (D-009) and plain employees have no directory access.
    f.api("GET", "/organization/structure", f.user("rev@test.local", roles=("exam_reviewer",)), 403)
    f.api("GET", "/organization/structure", t["dev"], 403)


# ---------------------------------------------------------------- moving an employee

def test_move_preview_and_move_keep_history(f, admin, db, org_tree):
    t = org_tree
    a = Assessment(name="Sales quiz", status="published", targets={"department_ids": [t["sales"]["id"]]})
    b = Assessment(name="Web quiz", status="published", targets={"department_ids": [t["web"]["id"]]})
    db.add_all([a, b])
    db.commit()
    dev = t["dev"]
    db.add(DepartmentMembership(user_id=dev.id, department_id=t["web"]["id"], started_at=a.created_at))
    db.commit()
    body = {"department_id": t["sales"]["id"], "manager_id": t["rep"].id}
    pv = f.api("POST", f"/employees/{dev.id}/move/preview", admin, 200, json=body).json()
    assert {c["field"] for c in pv["changes"]} == {"department", "manager"}
    assert pv["reporting_line"]["from"] == ["Leo Lead", "Hana Head"] and pv["reporting_line"]["to"] == ["Rep One"]
    assert {(x["name"], x["effect"]) for x in pv["assessments"]} == {("Sales quiz", "joins"), ("Web quiz", "leaves")}
    assert "kept" in pv["unchanged"]
    assert f.api("GET", f"/employees/{dev.id}", admin, 200).json()["department_id"] == t["web"]["id"]  # preview only
    # Circular: the head cannot be moved under someone who reports to them.
    f.api("POST", f"/employees/{t['head'].id}/move/preview", admin, 422, json={"manager_id": dev.id})
    f.api("POST", f"/employees/{t['head'].id}/move", admin, 422, json={"manager_id": dev.id})
    f.api("POST", f"/employees/{dev.id}/move", admin, 422, json={})  # nothing to change
    f.api("POST", f"/employees/{dev.id}/move", t["head"], 403, json=body)
    out = f.api("POST", f"/employees/{dev.id}/move", admin, 200, json={**body, "reason": "Re-org"}).json()
    assert out["employee"]["department_id"] == t["sales"]["id"] and out["employee"]["manager_id"] == t["rep"].id
    log = db.scalar(select(AuditLog).where(AuditLog.action == "employee.move"))
    assert log and log.new_values["reason"] == "Re-org" and log.old_values["department_id"] == t["web"]["id"]
    db.expire_all()
    hist = list(db.scalars(select(DepartmentMembership).where(DepartmentMembership.user_id == dev.id)
                           .order_by(DepartmentMembership.id)))
    assert hist[0].department_id == t["web"]["id"] and hist[0].ended_at is not None
    assert hist[-1].department_id == t["sales"]["id"] and hist[-1].ended_at is None
    assert db.get(Department, t["web"]["id"]).is_active  # nothing else touched


# ---------------------------------------------------------------- simplified setup: designations per department

def test_designation_inline_per_department_duplicates_and_filtering(f, admin):
    eng = _dept(f, admin, "Engineering")
    ops = _dept(f, admin, "Operations")
    r = f.api("POST", f"/departments/{eng['id']}/designations", admin, 201, json={"name": "Engineer"}).json()
    assert r["name"] == "Engineer" and r["department_ids"] == [eng["id"]]
    # Same name in the same department -> 409 (case-insensitive); in another department -> the existing one is linked.
    f.api("POST", f"/departments/{eng['id']}/designations", admin, 409, json={"name": " engineer "})
    linked = f.api("POST", f"/departments/{ops['id']}/designations", admin, 200, json={"name": "ENGINEER"}).json()
    assert linked["id"] == r["id"] and sorted(linked["department_ids"]) == sorted([eng["id"], ops["id"]])
    f.api("POST", f"/departments/{ops['id']}/designations", admin, 201, json={"name": "Dispatcher"})
    f.api("POST", f"/departments/{ops['id']}/designations", admin, 422, json={"name": ""})
    f.api("POST", "/departments/99999/designations", admin, 404, json={"name": "X"})
    # The employee form's designation dropdown is filtered to the selected department.
    assert {d["name"] for d in f.api("GET", f"/designations?department_id={eng['id']}", admin, 200).json()} == {"Engineer"}
    assert {d["name"] for d in f.api("GET", f"/designations?department_id={ops['id']}", admin, 200).json()} == {"Engineer", "Dispatcher"}
    for who in (f.user("emp@test.local"), f.user("head@test.local", roles=("department_head",))):
        f.api("POST", f"/departments/{eng['id']}/designations", who, 403, json={"name": "Hacker"})
    f.api("POST", f"/departments/{eng['id']}/deactivate", admin, 200)
    f.api("POST", f"/departments/{eng['id']}/designations", admin, 422, json={"name": "Late"})


def test_add_employee_duplicates_and_designation_must_match_department(f, admin):
    eng = _dept(f, admin, "Engineering")
    ops = _dept(f, admin, "Operations")
    dev = f.api("POST", f"/departments/{eng['id']}/designations", admin, 201, json={"name": "Developer"}).json()
    body = {"full_name": "Asha", "email": "asha@test.local", "employee_code": "E-1", "department_id": eng["id"],
            "designation_id": dev["id"]}
    out = f.api("POST", "/employees", admin, 201, json=body).json()
    assert out["roles"] == ["employee"] and out["designation"] == "Developer"
    r = f.api("POST", "/employees", admin, 409, json={**body, "email": "other@test.local"})
    assert "E-1" in r.json()["detail"]
    f.api("POST", "/employees", admin, 409, json={**body, "employee_code": "E-2", "email": "ASHA@test.local"})
    r = f.api("POST", "/employees", admin, 422, json={**body, "email": "b@test.local", "employee_code": "E-3",
                                                       "department_id": ops["id"]})
    assert "does not belong" in r.json()["detail"]
    f.api("POST", "/employees", f.user("emp@test.local"), 403, json={**body, "email": "c@test.local", "employee_code": "E-4"})
    st = f.api("GET", "/organization/setup-status", admin, 200).json()
    assert st["email_configured"] is False
