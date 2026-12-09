"""Deleting an exam: removed for good when nobody attempted it, retired (hidden, sessions cancelled, results kept)
when people did, refused while someone is taking it; name confirmation and permissions enforced."""
from sqlalchemy import select

from app.core import clock
from app.models import Assessment, AssessmentInstance, AuditLog, EvaluationResult

from .conftest import ist
from .test_dashboards_v2 import _setup, _sit


def _exam(f, admin, o, name="Delete me"):
    q = f.question(admin, f"{name} q", ["A", "B"], [0], skill_id=o["linux"]["id"])["id"]
    a = f.assessment(admin, [q], [o["emp"].id], pass_percentage=50)
    f.api("PUT", f"/assessments/{a['id']}", admin, 200, json={"name": name}) if a["name"] != name else None
    return a


def test_never_attempted_exam_is_removed_for_good(f, admin, db):
    o = _setup(f, admin, db)
    a = _exam(f, admin, o)
    inst = f.schedule_once(admin, a["id"], "2026-12-08T10:00", 60)
    name = db.get(Assessment, a["id"]).name

    f.api("DELETE", f"/assessments/{a['id']}?confirm_name=wrong", admin, 422)
    f.api("DELETE", f"/assessments/{a['id']}?confirm_name={name}", o["emp"], 403)
    prev = f.api("GET", f"/assessments/{a['id']}/delete-preview", admin, 200).json()
    assert prev["mode"] == "remove" and prev["attempts"] == 0 and prev["sessions"] == 1

    out = f.api("DELETE", f"/assessments/{a['id']}?confirm_name={name.upper()}", admin, 200).json()
    assert out["deleted"] and out["mode"] == "remove"
    db.expire_all()
    assert db.get(Assessment, a["id"]) is None and db.get(AssessmentInstance, inst["id"]) is None
    assert db.scalar(select(AuditLog).where(AuditLog.action == "assessment.delete")).new_values["mode"] == "remove"
    f.api("GET", f"/assessments/{a['id']}", admin, 404)


def test_attempted_exam_is_retired_and_results_kept(f, admin, db):
    o = _setup(f, admin, db)
    a = _exam(f, admin, o)
    done = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    future = f.schedule_once(admin, a["id"], "2026-12-20T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    _sit(f, o["emp"], done["id"], 0)
    name = db.get(Assessment, a["id"]).name
    assert f.api("GET", f"/assessments/{a['id']}/delete-preview", admin, 200).json()["mode"] == "retire"

    out = f.api("DELETE", f"/assessments/{a['id']}?confirm_name={name}", admin, 200).json()
    assert out["mode"] == "retire" and out["attempts"] == 1
    db.expire_all()
    assert db.get(Assessment, a["id"]).status == "deleted"
    assert db.get(AssessmentInstance, future["id"]).status == "cancelled"
    assert db.scalar(select(EvaluationResult)) is not None  # results kept
    listed = f.api("GET", "/assessments?page=1&page_size=50", admin, 200).json()["items"]
    assert a["id"] not in [x["id"] for x in listed]
    assert f.api("GET", "/assessments?status=deleted&page=1&page_size=50", admin, 200).json()["total"] == 1
    f.api("DELETE", f"/assessments/{a['id']}?confirm_name={name}", admin, 404)  # already deleted


def test_exam_in_progress_cannot_be_deleted(f, admin, db):
    o = _setup(f, admin, db)
    a = _exam(f, admin, o)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    f.api("POST", f"/exams/{inst['id']}/start", o["emp"], 200)
    name = db.get(Assessment, a["id"]).name
    assert f.api("GET", f"/assessments/{a['id']}/delete-preview", admin, 200).json()["in_progress"] == 1
    r = f.api("DELETE", f"/assessments/{a['id']}?confirm_name={name}", admin, 409)
    assert "taking this exam" in r.json()["detail"]
    assert db.get(Assessment, a["id"]).status != "deleted"
