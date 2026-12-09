"""Flagged-activity centre: review stages New → Under review → Reviewed → Resolved, the Close step, stage counts and
filters on the security overview (plan 2026-12-07 dashboards, Task 1)."""
from sqlalchemy import select

from app.models import AuditLog, ReviewQueueItem

from .test_integrity_api import world  # noqa: F401  (fixture)


def _row(f, actor, iid):
    return f.api("GET", f"/security/incidents/{iid}", actor, 200).json()["incident"]


def test_stage_new_then_under_review_on_assignment(f, admin, world):  # noqa: F811
    iid = world["inc"][world["ea"].id]
    row = _row(f, admin, iid)
    assert row["stage"] == "new" and row["outcome"] is None and row["closed_at"] is None
    f.api("POST", f"/security/incidents/{iid}/assign", admin, 200, json={"reviewer_id": world["rev"].id})
    assert _row(f, admin, iid)["stage"] == "under_review"
    other = world["inc"][world["eb"].id]
    f.api("POST", f"/security/incidents/{other}/resolve", admin, 200, json={"status": "escalated", "note": "look"})
    assert _row(f, admin, other)["stage"] == "under_review"


def test_queue_assignment_also_counts_as_under_review(f, admin, world, db):  # noqa: F811
    aid = world["att"][world["ea"].id]
    db.add(ReviewQueueItem(item_type="proctoring_flag", attempt_id=aid, summary="case", status="open",
                           assigned_to=world["rev"].id))
    db.commit()
    assert _row(f, admin, world["inc"][world["ea"].id])["stage"] == "under_review"


def test_classify_is_reviewed_and_close_is_resolved(f, admin, world, db):  # noqa: F811
    iid = world["inc"][world["ea"].id]
    f.api("POST", f"/security/incidents/{iid}/close", admin, 409)  # not reviewed yet
    f.api("POST", f"/security/incidents/{iid}/resolve", admin, 200, json={"status": "false_positive"})
    row = _row(f, admin, iid)
    assert row["stage"] == "reviewed" and row["outcome"] == "No issue"
    f.api("POST", f"/security/incidents/{iid}/close", world["ea"], 403)
    out = f.api("POST", f"/security/incidents/{iid}/close", admin, 200).json()
    assert out["stage"] == "resolved" and out["closed_at"] and out["outcome"] == "No issue"
    assert db.scalar(select(AuditLog.id).where(AuditLog.action == "incident.close",
                                               AuditLog.entity_id == str(iid))) is not None
    f.api("POST", f"/security/incidents/{iid}/close", admin, 409)  # already closed
    listed = f.api("GET", "/security/incidents?stage=resolved", admin, 200).json()["items"]
    assert [r["id"] for r in listed] == [iid]


def test_overview_stage_counts_and_filters(f, admin, world):  # noqa: F811
    eb_inc = world["inc"][world["eb"].id]
    f.api("POST", f"/security/incidents/{eb_inc}/resolve", admin, 200, json={"status": "confirmed", "note": "seen"})
    k = f.api("GET", "/security/overview", admin, 200).json()["kpis"]
    st = k["stages"]
    assert st == {"new": 1, "under_review": 0, "reviewed": 1, "resolved": 0} and k["total"] == 2
    none = f.api("GET", "/security/overview?event_type=camera_lost", admin, 200).json()["kpis"]
    assert none["total"] == 0
    one = f.api("GET", f"/security/overview?user_id={world['ea'].id}", admin, 200).json()["kpis"]
    assert one["total"] == 1 and one["stages"]["new"] == 1
    head = f.api("GET", "/security/overview", world["head"], 200).json()["kpis"]
    assert head["total"] == 1 and head["stages"]["new"] == 1  # Alpha's head sees Alpha only
    confirmed = _row(f, admin, eb_inc)
    assert confirmed["outcome"] == "Confirmed violation"


def test_reviewer_closes_only_assigned_cases(f, admin, world):  # noqa: F811
    iid = world["inc"][world["ea"].id]
    f.api("POST", f"/security/incidents/{iid}/resolve", admin, 200, json={"status": "technical_issue"})
    r = f.api("POST", f"/security/incidents/{iid}/close", world["rev"], None)
    assert r.status_code in (403, 404)
    f.api("POST", f"/security/incidents/{iid}/assign", admin, 200, json={"reviewer_id": world["rev"].id})
    assert f.api("POST", f"/security/incidents/{iid}/close", world["rev"], 200).json()["stage"] == "resolved"


def test_closed_incident_cannot_be_redecided(f, admin, world):  # noqa: F811
    """Final review #5: once closed, a case is final; re-deciding it is refused."""
    iid = world["inc"][world["ea"].id]
    f.api("POST", f"/security/incidents/{iid}/resolve", admin, 200, json={"status": "false_positive", "note": ""})
    f.api("POST", f"/security/incidents/{iid}/close", admin, 200)
    f.api("POST", f"/security/incidents/{iid}/resolve", admin, 409, json={"status": "escalated", "note": "again"})
