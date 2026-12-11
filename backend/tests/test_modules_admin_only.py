"""Modules: an employee may propose a module for themselves (it waits for approval), but cannot edit, approve,
assign or attach material to a module, and only a Super Administrator can delete (archive) one — checked directly against the API, not the screens. Modules
that employees proposed earlier are kept; their owners simply can no longer change them."""
from sqlalchemy import func, select

from app.models import Department, EmployeeProfile, Organization, WorkModule


def _people(f, db):
    org_id = db.scalar(select(Organization.id))
    lead = f.user("lead-ao@test.local", "Lena Lead", roles=("department_head",))
    dept = Department(organization_id=org_id, name="Billing AO", head_user_id=lead.id)
    db.add(dept)
    db.commit()
    emp = f.user("emp-ao@test.local", "Eli Employee", department_id=dept.id)
    return lead, emp


def _body(**kw):
    return {"name": "Refund handling", "topics": ["Refund rules"], **kw}


def test_employee_can_propose_their_own_module_but_not_one_for_someone_else(f, admin, db):
    lead, emp = _people(f, db)
    m = f.api("POST", "/modules", emp, 201, json=_body()).json()
    assert m["status"] == "pending" and m["user_id"] == emp.id   # waits for an administrator to approve it
    f.api("POST", "/modules", emp, 403, json=_body(name="For my lead", user_id=lead.id))
    assert db.scalar(select(func.count()).select_from(WorkModule)) == 1
    f.api("POST", f"/modules/{m['id']}/approve", emp, 403)
    assert f.api("POST", f"/modules/{m['id']}/approve", admin, 200).json()["status"] == "active"


def test_only_a_super_administrator_can_delete_a_module(f, admin, db):
    lead, emp = _people(f, db)
    mine = f.api("POST", "/modules", emp, 201, json=_body()).json()
    team = f.api("POST", "/modules", lead, 201, json=_body(name="Ledgers", user_id=emp.id)).json()
    for mid in (mine["id"], team["id"]):
        f.api("POST", f"/modules/{mid}/archive", emp, 403)
        r = f.api("POST", f"/modules/{mid}/archive", lead, 403).json()
        assert "Super Administrator" in r["detail"]
    assert f.api("POST", f"/modules/{team['id']}/archive", admin, 200).json()["status"] == "archived"
    assert f.api("POST", f"/modules/{mine['id']}/archive", admin, 200).json()["status"] == "archived"


def test_admin_module_is_active_at_once(f, admin, db):
    lead, emp = _people(f, db)
    m = f.api("POST", "/modules", admin, 201, json=_body()).json()
    assert m["status"] == "active"
    assert f.api("POST", "/modules", lead, 201, json=_body(name="Ledgers", user_id=emp.id)).json()["status"] == "active"


def test_employee_cannot_change_modules_even_their_own_old_proposal(f, admin, db):
    _, emp = _people(f, db)
    old = WorkModule(user_id=emp.id, name="Old proposal", topics=["A"], status="pending", created_by=emp.id)
    db.add(old)
    db.commit()
    official = f.api("POST", "/modules", admin, 201, json=_body()).json()
    for mid in (old.id, official["id"]):
        f.api("PUT", f"/modules/{mid}", emp, 403, json={"name": "Hijacked"})
        f.api("POST", f"/modules/{mid}/archive", emp, 403)
        f.api("POST", f"/modules/{mid}/approve", emp, 403)
        f.api("POST", f"/modules/{mid}/materials", emp, 403, files={"file": ("a.txt", b"hello", "text/plain")})
        f.api("POST", f"/modules/{mid}/materials/url", emp, 403, json={"title": "x", "url": "https://example.com"})
        f.api("POST", f"/modules/{mid}/assignments", emp, 403, json={"target_type": "user", "target_ids": [emp.id]})
    db.expire_all()
    assert db.get(WorkModule, old.id).name == "Old proposal"  # kept, untouched
    # an administrator can still deal with the old proposal
    assert f.api("POST", f"/modules/{old.id}/approve", admin, 200).json()["status"] == "active"


def test_a_manager_cannot_run_a_module_they_are_examined_on(f, admin, db):
    """Owning a module means sitting its exams. A manager without organisation-wide scope who adds a module for
    themselves gets it 'pending': someone above them approves and runs it; the owner cannot shape their own exam."""
    lead, emp = _people(f, db)
    m = f.api("POST", "/modules", lead, 201, json=_body(name="Team handbook")).json()
    assert m["status"] == "pending" and m["user_id"] == lead.id
    mid = m["id"]
    f.api("POST", f"/modules/{mid}/approve", lead, 403)
    assert f.api("POST", f"/modules/{mid}/approve", admin, 200).json()["status"] == "active"
    f.api("PUT", f"/modules/{mid}", lead, 403, json={"topics": ["Easy topic"]})
    f.api("POST", f"/modules/{mid}/materials/url", lead, 403, json={"title": "Wiki", "url": "https://example.com/wiki"})
    f.api("POST", f"/modules/{mid}/materials", lead, 403, files={"file": ("a.txt", b"hello", "text/plain")})
    f.api("POST", f"/modules/{mid}/pause", lead, 403)
    f.api("POST", f"/modules/{mid}/archive", lead, 403)
    f.api("POST", f"/modules/{mid}/assignments", lead, 403, json={"target_type": "user", "target_ids": [emp.id]})
    f.api("POST", f"/modules/{mid}/generate", lead, 403, json={"count": 2})
    f.api("POST", "/question-generator/generate", lead, 403, json={"module_id": mid, "count": 2})
    f.api("GET", f"/modules/{mid}/questions", lead, 403)
    f.api("POST", f"/modules/{mid}/questions/approve", lead, 403, json={})
    # Someone above them does all of it.
    assert f.api("PUT", f"/modules/{mid}", admin, 200, json={"name": "Team handbook v2"}).json()["name"] == "Team handbook v2"
    assert f.api("POST", f"/modules/{mid}/generate", admin, 200, json={"count": 2}).json()["created"] == 2


def test_an_administrator_still_generates_questions_for_a_library_module_they_created(f, admin, db):
    m = f.api("POST", "/modules", admin, 201, json=_body(name="Company handbook")).json()
    assert m["user_id"] == admin.id
    assert f.api("POST", f"/modules/{m['id']}/generate", admin, 200, json={"count": 2}).json()["created"] == 2


def test_a_manager_examined_on_a_module_through_an_assignment_cannot_reach_its_questions(f, admin, db):
    """D-076: the rule follows everyone examined on the module (owner + assigned), not only its owner."""
    lead, emp = _people(f, db)
    m = f.api("POST", "/modules", lead, 201, json=_body(name="Ledgers", user_id=emp.id)).json()
    assert m["status"] == "active"
    assert f.api("POST", f"/modules/{m['id']}/generate", lead, 200, json={"count": 2}).json()["created"] == 2
    assert len(f.api("GET", f"/modules/{m['id']}/questions", lead, 200).json()) == 2  # fine: not examined on it
    # The manager sits in the department they assign the module to, so they are now examined on it too.
    dept_id = db.scalar(select(EmployeeProfile.department_id).where(EmployeeProfile.user_id == emp.id))
    db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == lead.id)).department_id = dept_id
    db.commit()
    f.api("POST", f"/modules/{m['id']}/assignments", lead, 201, json={"target_type": "department", "target_ids": [dept_id]})
    f.api("GET", f"/modules/{m['id']}/questions", lead, 403)
    f.api("POST", f"/modules/{m['id']}/generate", lead, 403, json={"count": 2})
    f.api("POST", f"/modules/{m['id']}/questions/approve", lead, 403, json={})
    assert len(f.api("GET", f"/modules/{m['id']}/questions", admin, 200).json()) == 2


def test_question_analytics_needs_question_bank_permission(f, admin, db):
    """D-077: the report lists the wording of served questions, so report access alone is not enough."""
    lead, emp = _people(f, db)
    f.api("GET", "/question-analytics", lead, 403)
    f.api("GET", "/question-analytics", emp, 403)
    f.api("GET", "/question-analytics", admin, 200)
