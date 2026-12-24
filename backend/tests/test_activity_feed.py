"""Activity feeds built from existing records: the employee's own feed and the scoped organisation feed
(plan 2026-12-07 dashboards, Task 3)."""
from datetime import datetime, timezone

from app.core import clock
from app.models import LearningMaterial

from .conftest import ist
from .test_integrity_api import world  # noqa: F401  (fixture)
from .test_learning import _module, org  # noqa: F401  (fixture)
from .test_modules_workflow import _assign, _sit_two, _two_skill_exam


def _feed(f, user, path="/my/activity", qs="", expect=200):
    return f.api("GET", f"{path}?page_size=50{qs}", user, expect).json()


def test_my_activity_shows_own_lifecycle(f, admin, db, org):  # noqa: F811
    m = _module(f, admin, admin, name="Refunds 101")
    _assign(f, admin, m["id"], "user", [org.priya.id])
    a = _two_skill_exam(f, admin, org)
    aid = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    out = _feed(f, org.priya)
    kinds = [i["kind"] for i in out["items"]]
    assert {"module_assigned", "assessment_scheduled", "attempt_started", "attempt_submitted",
            "result_published"} <= set(kinds)
    ats = [i["at"] for i in out["items"]]
    assert ats == sorted(ats, reverse=True)
    res = next(i for i in out["items"] if i["kind"] == "result_published")
    assert res["link"] == f"/my/results/{aid}" and "Weekly check" in res["title"]
    assert next(i for i in out["items"] if i["kind"] == "module_assigned")["link"] == f"/my/learning/{m['id']}"
    raj = {i["kind"] for i in _feed(f, org.raj)["items"]}
    assert not raj & {"attempt_started", "attempt_submitted", "result_published", "module_assigned"}


def test_my_activity_hides_incident_notes(f, admin, world):  # noqa: F811
    iid = world["inc"][world["ea"].id]
    f.api("POST", f"/security/incidents/{iid}/notes", admin, 201, json={"body": "Looked at the timeline"})
    mine = {i["kind"] for i in _feed(f, world["ea"])["items"]}
    assert "incident_note" not in mine and "attempt_started" in mine
    org_kinds = {i["kind"] for i in _feed(f, admin, "/dashboard/activity")["items"]}
    assert "incident_note" in org_kinds


def test_org_activity_scoped_and_filtered(f, admin, world):  # noqa: F811
    head_items = _feed(f, world["head"], "/dashboard/activity")["items"]
    assert head_items and {i["user_id"] for i in head_items if i["user_id"]} == {world["ea"].id}
    _feed(f, world["head"], "/dashboard/activity", f"&user_id={world['eb'].id}", expect=403)
    only = _feed(f, admin, "/dashboard/activity", "&kind=attempt_started")["items"]
    assert len(only) == 2 and {i["kind"] for i in only} == {"attempt_started"}
    _feed(f, world["ea"], "/dashboard/activity", expect=403)  # employees have no organisation feed


def test_activity_paging_stable_with_equal_timestamps(f, admin, db, org):  # noqa: F811
    m = _module(f, admin, admin, name="Bulk")
    _assign(f, admin, m["id"], "user", [org.priya.id])
    same = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)
    for i in range(25):
        db.add(LearningMaterial(module_id=m["id"], kind="file", title=f"Doc {i}", status="ready", processed_at=same))
    db.commit()
    seen = []
    for page in (1, 2, 3):
        out = f.api("GET", f"/my/activity?page={page}&page_size=10&kind=material_updated", org.priya, 200).json()
        seen += [i["id"] for i in out["items"]]
        assert out["has_more"] is (page < 3)
    assert len(seen) == 25 and len(set(seen)) == 25


def test_org_activity_for_reviewer_uses_assignment_scope(f, admin, world):  # noqa: F811
    """Final review #1: an Assessment Reviewer has no directory access; with nothing assigned the feed is empty."""
    items = _feed(f, world["rev"], "/dashboard/activity")["items"]
    assert {i["user_id"] for i in items if i["user_id"]} == set()


def test_a_result_is_listed_on_the_day_it_was_released(f, admin, db):
    """Evaluated on the 7th, released when the examination closes on the 8th: it belongs to the 8th."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    emp = f.user("late@test.local", "Late Release")
    q = f.question(admin, "Release q", ["A", "B"], [0])
    a = f.assessment(admin, [q["id"]], [emp.id], result_policy="after_close")
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 24 * 60)
    clock.set_now(ist(2026, 12, 7, 10, 1))
    st = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", emp, 200, headers={"X-Exam-Session": st["session_token"]})
    clock.set_now(ist(2026, 12, 8, 12, 0))
    assert [i["kind"] for i in _feed(f, emp, qs="&start=2026-12-08&kind=result_published")["items"]] == ["result_published"]
    assert _feed(f, emp, qs="&start=2026-12-07&end=2026-12-07&kind=result_published")["items"] == []
