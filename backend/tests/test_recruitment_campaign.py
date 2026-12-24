"""Recruitment campaigns: skill weights decide the split, one difficulty for everyone, a preview that saves nothing,
chosen candidates only, strict papers and proctored by default, and large campaigns that survive an interruption."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import (Assessment, AssessmentAssignment, AssessmentInstance, Campaign, CandidateApplication,
                        CandidateCredential, EmailNotificationJob, Organization, QuestionAllocation, Skill, User)
from app.modules.campaigns import service as campaigns
from app.modules.recruitment import assessment
from app.modules.recruitment.planning import difficulty_split, weighted_split

from .conftest import ist


@pytest.fixture()
def shop(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    skills = {n: Skill(name=n) for n in ("Docker", "Linux", "Terraform")}
    db.add_all(skills.values())
    db.commit()
    for name in skills:
        for i in range(16):
            f.question(admin, f"{name} item{i} alpha{i} omega{i} {name.lower()}{i}", ["right", "wrong"], [0],
                       skill_id=skills[name].id, difficulty=("easy", "medium", "medium", "hard")[i % 4])
    recruiter = f.user("rec@test.local", "Rhea", roles=("recruiter",))
    job = f.api("POST", "/recruitment/jobs", recruiter, 201, json={"title": "Engineer", "skills": [
        {"skill_id": skills["Linux"].id, "weight": 3}, {"skill_id": skills["Docker"].id, "weight": 1},
        {"skill_id": skills["Terraform"].id, "importance": "preferred", "weight": 2}]}).json()
    f.api("POST", f"/recruitment/jobs/{job['id']}/candidates", recruiter, 200,
          json={"candidates": [{"full_name": f"Person {i}", "email": f"p{i}@example.org"} for i in range(4)]})
    return {"rec": recruiter, "job": job, "skills": skills}


def _body(**kw):
    return {"name": "Screening", "question_count": 4, "duration_minutes": 20, "window_hours": 24, **kw}


def _post(f, s, what="assessment", expect=201, **kw):
    return f.api("POST", f"/recruitment/jobs/{s['job']['id']}/{what}", s["rec"], expect, json=_body(**kw)).json()


def _apps(f, s):
    rows = f.api("GET", f"/recruitment/applications?job_id={s['job']['id']}&page=1", s["rec"], 200).json()["items"]
    return sorted(rows, key=lambda r: r["candidate"])


# ---------------------------------------------------------------- the split

@pytest.mark.parametrize("total,weights,expected", [
    (4, [3, 1], [3, 1]), (20, [1, 1, 1], [7, 7, 6]), (10, [50, 30, 20], [5, 3, 2]), (5, [100, 1, 1], [3, 1, 1]),
    (3, [9, 1, 1], [1, 1, 1]), (7, [2, 2, 1], [3, 3, 1]),
])
def test_weights_split_the_exact_total_the_same_way_every_time(total, weights, expected):
    pairs = list(enumerate(weights))
    out = weighted_split(total, pairs)
    assert list(out.values()) == expected and sum(out.values()) == total
    assert out == weighted_split(total, pairs)


def test_difficulty_is_the_same_for_every_paper_and_never_more_than_the_bank_has():
    split, loose = difficulty_split(10, {"easy": 300, "medium": 500, "hard": 200}, 10)
    assert split == {"easy": 3, "medium": 5, "hard": 2} and loose == 0
    split, loose = difficulty_split(4, {"easy": 0, "medium": 40, "hard": 0}, 10)
    assert split == {"medium": 4} and loose == 0
    split, loose = difficulty_split(4, {"easy": 3, "medium": 3, "hard": 3}, 2)  # 9 questions, 8 needed, in uneven piles
    assert split == {"easy": 1, "medium": 1, "hard": 1} and loose == 1


def test_a_heavier_skill_gets_more_questions_and_papers_have_the_same_shape(f, admin, db, shop):
    out = _post(f, shop)
    a = db.get(Assessment, out["assessment_id"])
    n = {}
    for r in a.settings["blueprint"]:
        n[r["skill_id"]] = n.get(r["skill_id"], 0) + r["count"]
    assert n == {shop["skills"]["Linux"].id: 3, shop["skills"]["Docker"].id: 1}   # preferred skill not tested
    assert a.mode == "proctored" and a.settings["paper_mode"] == "unique"            # the defaults
    users = list(db.scalars(select(AssessmentAssignment.user_id).where(AssessmentAssignment.instance_id == out["instance_id"])))
    papers = [f.api("GET", f"/instances/{out['instance_id']}/allocation/papers/{u}", admin, 200).json() for u in users]
    shapes = {tuple(sorted((q["skill"], q["difficulty"]) for q in p)) for p in papers}
    assert len(papers) == 4 and len(shapes) == 1
    assert len({q["question_id"] for p in papers for q in p}) == 16


def test_preferred_skills_are_tested_only_when_chosen(f, db, shop):
    out = _post(f, shop, question_count=6, include_preferred=True)
    assert {b["skill"]: b["count"] for b in out["blueprint"]} == {"Linux": 3, "Docker": 1, "Terraform": 2}


# ---------------------------------------------------------------- choosing candidates and the preview

def test_only_the_chosen_candidates_are_invited_and_choosing_nobody_invites_nobody(f, db, shop):
    ids = [a["id"] for a in _apps(f, shop)]
    _post(f, shop, expect=422, application_ids=[])
    out = _post(f, shop, application_ids=ids[:2])
    assert out["candidates"] == 2
    assert [a["has_assessment"] for a in _apps(f, shop)] == [True, True, False, False]


def test_the_preview_shows_everything_and_saves_nothing(f, db, shop):
    apps = _apps(f, shop)
    f.api("POST", f"/recruitment/applications/{apps[3]['id']}/stage", shop["rec"], 200, json={"stage": "rejected"})
    _post(f, shop, application_ids=[apps[0]["id"]])
    f.user("p1@example.org", "Person 1")  # became an employee
    before = {m: db.scalar(select(func.count()).select_from(m)) for m in
              (Assessment, AssessmentInstance, CandidateCredential, EmailNotificationJob, User, Campaign, QuestionAllocation)}
    p = _post(f, shop, "assessment/preview", 200)
    assert [c["candidate"] for c in p["eligible"]] == ["Person 2"]
    assert [c["candidate"] for c in p["invited"]] == ["Person 0"]
    assert p["excluded"][0]["candidate"] == "Person 3" and "rejected" in p["excluded"][0]["reason"].lower()
    assert p["invalid"][0]["candidate"] == "Person 1" and "employee" in p["invalid"][0]["reason"]
    assert p["ok"] is True and p["questions"] == 4 and p["mode"] == "proctored" and p["email_ready"] is False
    assert {s["skill"]: s["count"] for s in p["skills"]} == {"Linux": 3, "Docker": 1}
    assert len(p["sample"]) == 4 and "is_correct" not in str(p["sample"])
    db.expire_all()
    assert before == {m: db.scalar(select(func.count()).select_from(m)) for m in before}


def test_a_short_bank_is_explained_in_the_preview_and_blocks_publishing(f, db, shop):
    p = _post(f, shop, "assessment/preview", 200, question_count=30)
    assert p["ok"] is False and p["questions"] == 30                    # never lowered quietly
    row = next(x for x in p["shortage"] if x["skill"] == "Linux")
    assert row["need"] > row["have"] == 16 and row["missing"] == row["need"] - 16
    r = _post(f, shop, expect=409, question_count=30)
    assert "Linux needs" in str(r["detail"])
    assert db.scalar(select(func.count()).select_from(Assessment)) == 0


# ---------------------------------------------------------------- large campaigns

@pytest.fixture()
def large(monkeypatch):
    monkeypatch.setattr(campaigns, "BACKGROUND_FROM", 3)
    monkeypatch.setattr(assessment, "CHUNK", 1)


def test_a_large_campaign_is_queued_counted_and_finished_by_the_worker(f, db, shop, large):
    out = _post(f, shop)
    assert out["status"] == "queued" and out["candidates"] == 4 and "instance_id" not in out
    c = f.api("GET", f"/campaigns/{out['campaign_id']}", shop["rec"], 200).json()
    assert c["status"] == "queued" and c["total"] == 4 and c["credentials"] == 0
    # The same people cannot be taken by a second campaign meanwhile.
    _post(f, shop, expect=409)
    while campaigns.run_due(db, budget=0):
        pass
    c = f.api("GET", f"/campaigns/{out['campaign_id']}", shop["rec"], 200).json()
    assert c["status"] == "done" and c["accounts"] == c["assignments"] == c["papers"] == c["credentials"] == 4
    # No mail server: the details are handed over once and are then gone.
    first = f.api("POST", f"/campaigns/{c['id']}/credentials", shop["rec"], 200).json()["credentials"]
    assert len({x["username"] for x in first}) == 4
    f.api("POST", f"/campaigns/{c['id']}/credentials", shop["rec"], 410)
    r = f.client.post("/api/auth/candidate-login", json={"username": first[0]["username"], "password": first[0]["password"]})
    assert r.status_code == 200
    assert first[0]["password"] not in str(db.get(Campaign, c["id"]).__dict__)


def test_an_interrupted_campaign_carries_on_without_giving_anything_twice(f, db, shop, large, monkeypatch):
    out = _post(f, shop)
    real, calls = assessment.credentials.issue, []

    def dies(*a, **k):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("the server stopped")
        return real(*a, **k)
    monkeypatch.setattr(assessment.credentials, "issue", dies)
    campaigns.run_due(db, budget=60)
    c = f.api("GET", f"/campaigns/{out['campaign_id']}", shop["rec"], 200).json()
    assert c["status"] == "queued" and c["credentials"] == 2 and "server stopped" not in str(c)  # not called finished
    clock.set_now(clock.now() + timedelta(minutes=5))
    while campaigns.run_due(db, budget=60):
        pass
    c = f.api("GET", f"/campaigns/{out['campaign_id']}", shop["rec"], 200).json()
    assert c["status"] == "done" and c["credentials"] == 4
    for model, n in ((Assessment, 1), (AssessmentInstance, 1), (AssessmentAssignment, 4), (CandidateCredential, 4)):
        assert db.scalar(select(func.count()).select_from(model)) == n, model
    assert len(f.api("POST", f"/campaigns/{c['id']}/credentials", shop["rec"], 200).json()["credentials"]) == 4


def test_a_campaign_that_cannot_be_published_frees_its_candidates_and_says_so(f, db, shop, large, monkeypatch):
    out = _post(f, shop)

    def broken(*a, **k):
        raise RuntimeError("no")
    monkeypatch.setattr(assessment.exams, "publish", broken)
    for _ in range(campaigns.MAX_TRIES + 1):
        campaigns.run_due(db, budget=60)
        clock.set_now(clock.now() + timedelta(hours=1))
    c = f.api("GET", f"/campaigns/{out['campaign_id']}", shop["rec"], 200).json()
    assert c["status"] == "failed" and c["error"]
    assert db.scalar(select(func.count()).select_from(Assessment)) == 0
    assert set(db.scalars(select(CandidateApplication.campaign_id))) == {None}


def test_a_campaign_is_seen_only_by_people_who_may_see_the_job(f, db, shop, large):
    out = _post(f, shop)
    other = f.user("plain@test.local", "Plain")
    f.api("GET", f"/campaigns/{out['campaign_id']}", other, 404)
    f.api("POST", f"/campaigns/{out['campaign_id']}/credentials", other, 404)
    assert db.scalar(select(func.count()).select_from(Organization)) == 1
