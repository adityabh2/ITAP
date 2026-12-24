"""One examination for many employees is made in the background: exactly one, finished after an interruption, and
everybody with a paper of their own."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import Assessment, AssessmentAssignment, AssessmentInstance, Campaign, QuestionAllocation, Skill
from app.modules.assessments import exam_creation
from app.modules.campaigns import service as campaigns

from .conftest import ist


@pytest.fixture()
def team(f, admin, db, monkeypatch):
    monkeypatch.setattr(campaigns, "BACKGROUND_FROM", 3)
    clock.set_now(ist(2026, 12, 7, 10, 0))
    s = Skill(name="Docker")
    db.add(s)
    db.commit()
    for i in range(24):
        f.question(admin, f"Docker item{i} alpha{i} omega{i} docker{i}", ["right", "wrong"], [0], skill_id=s.id,
                   difficulty=("easy", "medium", "medium", "hard")[i % 4])
    people = [f.user(f"e{i}@test.local", f"Emp {i}") for i in range(4)]
    return {"skill": s.id, "ids": [p.id for p in people]}


def _make(f, admin, t, expect=201, **kw):
    return f.api("POST", "/assessments/quick-create", admin, expect, json={
        "template": "custom", "name": "Docker check", "skill_ids": [t["skill"]], "user_ids": t["ids"], "question_count": 4,
        "level": "intermediate", "publish_mode": "now", **kw}).json()


def test_a_large_examination_is_queued_and_made_once(f, admin, db, team):
    out = _make(f, admin, team, request_key="k1")
    assert out["status"] == "queued" and out["people"] == 4 and out["assessment_id"] is None
    assert _make(f, admin, team, request_key="k1")["campaign_id"] == out["campaign_id"]  # a double click
    assert campaigns.run_due(db) == 1 and campaigns.run_due(db) == 0
    c = f.api("GET", f"/campaigns/{out['campaign_id']}", admin, 200).json()
    assert c["status"] == "done" and c["assignments"] == c["papers"] == c["total"] == 4 and c["instance_id"]
    given = list(db.scalars(select(QuestionAllocation.question_id)))
    assert len(given) == len(set(given)) == 16
    assert db.scalar(select(func.count()).select_from(Assessment)) == 1


def test_an_interruption_leaves_one_examination(f, admin, db, team, monkeypatch):
    out = _make(f, admin, team)
    real, calls = exam_creation.service.create_schedule, []

    def dies(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the server stopped")
        return real(*a, **k)
    monkeypatch.setattr(exam_creation.service, "create_schedule", dies)
    campaigns.run_due(db)
    assert f.api("GET", f"/campaigns/{out['campaign_id']}", admin, 200).json()["status"] == "queued"
    clock.set_now(clock.now() + timedelta(minutes=5))
    campaigns.run_due(db)
    assert f.api("GET", f"/campaigns/{out['campaign_id']}", admin, 200).json()["status"] == "done"
    for model, n in ((Assessment, 1), (AssessmentInstance, 1), (AssessmentAssignment, 4)):
        assert db.scalar(select(func.count()).select_from(model)) == n, model


def test_a_shortage_is_refused_before_anything_is_queued(f, admin, db, team):
    r = _make(f, admin, team, expect=409, question_count=10)
    assert "uestions needed" in str(r["detail"])
    assert db.scalar(select(func.count()).select_from(Campaign)) == 0


def test_a_draft_is_never_queued(f, admin, db, team):
    out = _make(f, admin, team, publish_mode="draft")
    assert out["status"] == "draft" and out["assessment_id"]


def test_the_live_check_covers_personal_papers(f, admin, db, team):
    """Papers made from each person's own topics are checked while the examination is being written, not only on publish."""
    from app.models import ExpertiseTopic, UserTopic
    topic = ExpertiseTopic(name="Docker", key="docker")
    db.add(topic)
    db.commit()
    db.add_all([UserTopic(user_id=u, topic_id=topic.id) for u in team["ids"][:3]])
    db.commit()

    def check(ids, n):
        return f.api("POST", "/assessment-templates/precheck", admin, 200, json={
            "template": "custom", "personal_topics": True, "user_ids": ids, "questions": n, "unique_papers": True,
            "level": "intermediate", "mix": {"easy": 0.25, "medium": 0.5, "hard": 0.25}}).json()
    enough = check(team["ids"][:3], 4)
    assert enough["ok"] and enough["people_count"] == 3 and enough["eligible"] == 24
    short = check(team["ids"][:3], 10)  # 30 wanted, 24 in the bank
    assert not short["ok"] and short["needed"] == 6 and short["shortage"] == [{"skill_id": team["skill"], "skill": "Docker", "missing": 6, "mix": {"easy": 3, "medium": 3, "hard": 0}}]
    nothing = check(team["ids"], 4)  # the fourth person has no topic at all
    assert not nothing["ok"] and "Emp 3" in " ".join(nothing["advice"]) and nothing["without_topics"] == ["Emp 3"]
