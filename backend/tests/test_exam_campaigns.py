"""Named campaigns: made before or while creating an examination, and used again for the next one."""
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.models import Assessment, AssessmentRule
from app.modules.campaigns import service as campaigns

from .test_internal_campaign import _make, team  # noqa: F401


def _new(f, admin, expect=201, **kw):
    return f.api("POST", "/exam-campaigns", admin, expect, json={"name": "Winter check", **kw}).json()


def test_a_campaign_groups_its_examinations_and_counts_them(f, admin, db, team):  # noqa: F811
    c = _new(f, admin, description=" For everyone ", audience={"user_ids": team["ids"][:2]})
    assert (c["people"], c["exams"], c["description"], c["average_percent"]) == (2, 0, "For everyone", None)
    out = _make(f, admin, {**team, "ids": team["ids"][:2]}, exam_campaign_id=c["id"])
    _make(f, admin, {**team, "ids": team["ids"][2:]}, name="Another")
    listed = f.api("GET", f"/assessments?internal=true&page=1&exam_campaign_id={c['id']}", admin, 200).json()
    assert [a["id"] for a in listed["items"]] == [out["assessment_id"]]
    assert f.api("GET", f"/assessments/{out['assessment_id']}", admin, 200).json()["exam_campaign"] == "Winter check"
    now = f.api("GET", "/exam-campaigns", admin, 200).json()[0]
    assert (now["exams"], now["assigned"], now["completed"]) == (1, 2, 0)


def test_changing_the_campaign_leaves_its_examinations_alone(f, admin, db, team):  # noqa: F811
    c = _new(f, admin, audience={"user_ids": team["ids"][:2]})
    aid = _make(f, admin, {**team, "ids": team["ids"][:2]}, exam_campaign_id=c["id"])["assessment_id"]
    f.api("PUT", f"/exam-campaigns/{c['id']}", admin, 200, json={"name": "Renamed", "audience": {"user_ids": team["ids"]}})
    db.expire_all()
    a = db.get(Assessment, aid)
    assert sorted(a.targets["user_ids"]) == sorted(team["ids"][:2]) and a.exam_campaign_id == c["id"]
    body = f.api("GET", f"/assessments/{aid}", admin, 200).json()        # editing the examination keeps it in the campaign
    f.api("PUT", f"/assessments/{aid}", admin, 200, json={k: body[k] for k in ("name", "kind", "mode", "settings", "targets")})
    db.expire_all()
    assert db.get(Assessment, aid).exam_campaign_id == c["id"]


def test_a_large_examination_made_in_the_background_belongs_to_it_too(f, admin, db, team):  # noqa: F811
    c = _new(f, admin)
    assert c["people"] is None and c["audience"]["user_ids"] == []
    assert _make(f, admin, team, exam_campaign_id=c["id"])["status"] == "queued"
    assert campaigns.run_due(db) == 1
    assert db.scalar(select(Assessment)).exam_campaign_id == c["id"]


def test_a_repeating_rule_keeps_its_campaign(f, admin, db, team):  # noqa: F811
    from app.modules.assessment_rules import service as rules
    c = _new(f, admin)
    day = (clock.now() + timedelta(days=1)).date()
    f.api("POST", "/assessment-automation/rules", admin, 201, json={
        "name": "Weekly Docker", "trigger": "weekly", "template": "custom", "skill_ids": [team["skill"]], "user_ids": team["ids"][:2],
        "questions": 4, "needs_approval": False, "is_active": True, "weekday": day.weekday(), "time": "10:00",
        "exam_campaign_id": c["id"]})
    assert rules._fields(db.scalar(select(AssessmentRule)))["exam_campaign_id"] == c["id"]
    f.api("DELETE", f"/exam-campaigns/{c['id']}", admin, 409)


def test_names_archive_and_delete(f, admin, db, team):  # noqa: F811
    c = _new(f, admin)
    _new(f, admin, 409, name="winter CHECK")
    _new(f, admin, 422, name="   ")
    f.api("POST", f"/exam-campaigns/{c['id']}/archive", admin, 200, json={"archived": True})
    assert f.api("GET", "/exam-campaigns", admin, 200).json() == []
    assert len(f.api("GET", "/exam-campaigns?archived=true", admin, 200).json()) == 1
    f.api("DELETE", f"/exam-campaigns/{c['id']}", admin, 200)
    _make(f, admin, team, expect=422, exam_campaign_id=c["id"])
    f.api("GET", "/exam-campaigns", f.user("plain@test.local"), 403)
