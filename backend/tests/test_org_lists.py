"""Department and designation lists: one definition of "employees" (active people), required-skill counts, and a number
of statements that does not grow with the list."""
from sqlalchemy import event, select

from app.models import EmployeeProfile, User


def _place(db, user, dept_id=None, desig_id=None):
    p = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user.id))
    p.department_id, p.designation_id = dept_id, desig_id
    db.commit()


def test_counts_are_active_people_everywhere_and_follow_deactivation(f, admin, db):
    dept = f.api("POST", "/departments", admin, 201, json={"name": "Quality"}).json()["id"]
    desig = f.api("POST", "/designations", admin, 201, json={"name": "Tester", "department_ids": [dept]}).json()["id"]
    a, b = f.user("a1@test.local"), f.user("b1@test.local")
    for u in (a, b):
        _place(db, u, dept, desig)

    def counts():
        d = next(x for x in f.api("GET", "/departments", admin, 200).json() if x["id"] == dept)["member_count"]
        g = next(x for x in f.api("GET", "/designations", admin, 200).json() if x["id"] == desig)["employee_count"]
        s = f.api("GET", "/designations?sort=-employees&page=1", admin, 200).json()["items"]
        return d, g, next(x for x in s if x["id"] == desig)["employee_count"]
    assert counts() == (2, 2, 2)
    db.get(User, b.id).status = "inactive"
    db.commit()
    assert counts() == (1, 1, 1)
    assert db.scalar(select(EmployeeProfile.department_id).where(EmployeeProfile.user_id == b.id)) == dept  # history kept


def test_required_skills_can_be_read_on_their_own(f, admin):
    emp = f.user("plain@test.local")
    dept = f.api("POST", "/departments", admin, 201, json={"name": "Quality"}).json()["id"]
    desig = f.api("POST", "/designations", admin, 201, json={"name": "Tester"}).json()["id"]
    for kind, i in (("departments", dept), ("designations", desig)):
        assert f.api("GET", f"/{kind}/{i}/skills", admin, 200).json() == {"competencies": []}
        f.api("POST", f"/{kind}/{i}/skills", admin, json={"skills": [{"name": "Docker"}, {"name": "Ansible"}], "required_level": 4})
        got = f.api("GET", f"/{kind}/{i}/skills", admin, 200).json()["competencies"]
        assert [(c["skill"], c["required_level"]) for c in got] == [("Ansible", 4), ("Docker", 4)]
        assert next(x for x in f.api("GET", f"/{kind}", admin, 200).json() if x["id"] == i)["skill_count"] == 2
        assert f.api("GET", f"/{kind}/{i}/skills", emp).status_code == 403
        assert f.api("GET", f"/{kind}/99999/skills", admin).status_code == 404


def test_the_lists_do_not_ask_the_database_once_per_row(f, admin, db):
    def statements(path):
        n = []
        hook = lambda *a: n.append(1)  # noqa: E731
        event.listen(db.get_bind(), "before_cursor_execute", hook)
        try:
            f.api("GET", path, admin, 200)
        finally:
            event.remove(db.get_bind(), "before_cursor_execute", hook)
        return len(n)
    for i in range(2):
        f.api("POST", "/departments", admin, 201, json={"name": f"D{i}"})
        f.api("POST", "/designations", admin, 201, json={"name": f"T{i}"})
    few = statements("/departments"), statements("/designations")
    for i in range(2, 12):
        f.api("POST", "/departments", admin, 201, json={"name": f"D{i}"})
        d = f.api("POST", "/designations", admin, 201, json={"name": f"T{i}"}).json()["id"]
        f.api("POST", f"/designations/{d}/skills", admin, json={"skills": [{"name": f"S{i}"}]})
    assert (statements("/departments"), statements("/designations")) == few


def test_employee_list_counts_each_account_state(f, admin, db):
    people = [f.user(f"st{i}@test.local", f"State {i}") for i in range(5)]
    for u, status in zip(people, ("active", "invited", "pending_approval", "inactive", "candidate")):
        u.status = status
    db.commit()

    def page(**kw):
        query = "&".join(f"{k}={v}" for k, v in kw.items())
        return f.api("GET", f"/employees?q=State&{query}", admin).json()
    # A recruitment candidate is never an employee, whatever the filter.
    assert page()["counts"] == {"active": 1, "pending": 2, "inactive": 1, "all": 4}
    pending = page(account="pending")
    assert pending["total"] == 2 and pending["counts"]["all"] == 4
    assert {i["full_name"] for i in page(account="inactive")["items"]} == {"State 3"}
