"""The demo loader builds a coherent organisation through the real services (small scale for speed)."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.demo import DEMO_DOMAIN, DemoDataExists, demo_counts, demo_exists, load_demo, reset_demo
from app.models import (Assessment, AssessmentInstance, EmployeeProfile, MonthlyPerformanceReview, PerformanceReviewCycle,
                        QuestionAllocation, User, WorkModule)

PASSWORD = "DemoPassw0rd42"


@pytest.fixture()
def demo(db):
    lines: list[str] = []
    summary = load_demo(db, 0.3, history_days=35, review_months=2, seed=7, password=PASSWORD, out=lines.append)
    return summary


def test_demo_loader_builds_a_complete_organisation(demo, db, f):
    s = demo
    assert s["departments"] == 5
    assert s["employees"] >= 15 and s["employees_active"] < s["employees"]  # invited + leaver
    assert s["questions"] >= 250
    assert s["assessments"] >= 6
    assert s["attempts"] > 20 and s["results"] > 20
    assert 0 < s["passed"] < s["results"]  # realistic spread: some pass, some fail
    assert s["missed"] > 0
    assert s["unique_allocations"] > 0 and s["unique_paper_instances"] > 0
    assert s["instances_upcoming"] > 0
    assert s["proctoring_events"] > 0 and s["review_queue"] > 0
    assert s["work_items"] > 50 and s["work_verified"] > 0
    assert s["goals"] > 0 and s["projects"] == 10
    assert s["review_cycles"] == 3 and s["reviews_published"] > 0
    assert s["development_plans"] > 0
    assert s["email_failed"] == 1 and s["email_sent"] > 0
    assert clock._override is None  # the simulated clock is restored

    # Work modules: two per participating person, all approved, questions generated (some still drafts), and a
    # module assessment with unique per-person papers that is open right now.
    assert s["work_modules"] >= 8 and s["work_modules_active"] == s["work_modules"]
    assert s["module_questions"] > s["module_questions_draft"] > 0
    module_check = db.scalar(select(Assessment).where(Assessment.name == "Work Module Check-in"))
    assert module_check and module_check.settings["paper_mode"] == "unique"
    assert module_check.settings["blueprint"][0]["scope"] == "own_modules"
    inst = db.scalar(select(AssessmentInstance).where(AssessmentInstance.assessment_id == module_check.id))
    assert clock.aware(inst.opens_at) <= clock.now() < clock.aware(inst.closes_at) and inst.status == "scheduled"
    papers = list(db.scalars(select(QuestionAllocation).where(QuestionAllocation.instance_id == inst.id)))
    assert papers and len({p.question_id for p in papers}) == len(papers)  # zero overlap

    # Every demo account is on the marker domain; the current month's cycle is open with pending reviews.
    emails = list(db.scalars(select(User.email).join(EmployeeProfile, EmployeeProfile.user_id == User.id)))
    assert all(e.endswith("@" + DEMO_DOMAIN) for e in emails)
    current = db.scalar(select(PerformanceReviewCycle).order_by(PerformanceReviewCycle.period_month.desc()))
    assert current.period_month == clock.now().strftime("%Y-%m")
    statuses = list(db.scalars(select(MonthlyPerformanceReview.status).where(MonthlyPerformanceReview.cycle_id == current.id)))
    assert statuses and all(st in ("pending_self", "pending_manager") for st in statuses)

    director = db.scalar(select(User).where(User.email == s["director_login"]))
    org = f.api("GET", "/dashboard/organization", director, 200).json()
    assert org["total_employees"] >= 14
    assert org["department_performance"] and org["completed_examinations"] > 0
    assert org["top_skill_gaps"] and org["pass_rate_pct"] is not None

    # With no cycle chosen the dashboard shows the latest cycle that already has final ratings (so its charts are
    # never empty); the open current-month cycle, with its pending self-reviews, is still available explicitly.
    perf_default = f.api("GET", "/dashboard/performance", director, 200).json()
    assert len(perf_default["rating_trend"]) >= 2
    assert perf_default["default_reason"] == "latest_with_ratings"
    assert sum(x["count"] for x in perf_default["rating_distribution"]) > 0
    perf_current = f.api("GET", f"/dashboard/performance?cycle_id={current.id}", director, 200).json()
    assert perf_current["pending_self_reviews"] > 0
    assert sum(x["count"] for x in perf_default["skill_gap_distribution"]) > 0
    closed = db.scalar(select(PerformanceReviewCycle.id).where(PerformanceReviewCycle.period_month < current.period_month)
                       .order_by(PerformanceReviewCycle.period_month))
    perf_closed = f.api("GET", f"/dashboard/performance?cycle_id={closed}", director, 200).json()
    assert sum(x["count"] for x in perf_closed["rating_distribution"]) > 0

    start = (clock.now() - timedelta(days=40)).isoformat()
    assess = f.api("GET", "/dashboard/assessments", director, 200, params={"start": start}).json()
    assert sum(x["count"] for x in assess["score_distribution"]) > 0
    assert assess["completed"] > 0 and assess["missed"] > 0
    assert assess["proctoring_flags"]

    # Employees can sign in with the demo password.
    r = f.client.post("/api/auth/login", json={"email": s["director_login"], "password": PASSWORD})
    assert r.status_code == 200, r.text


def test_demo_loader_refuses_twice_and_reset_removes_only_demo_rows(demo, db, f, admin):
    with pytest.raises(DemoDataExists):
        load_demo(db, 0.3, history_days=35, review_months=2, password=PASSWORD, out=lambda *_: None)
    removed = reset_demo(db, out=lambda *_: None)
    assert removed.get("attempts") and removed.get("work_items")
    assert not demo_exists(db)
    assert demo_counts(db)["employees"] == 0
    assert db.scalar(select(Assessment.id)) is None
    assert db.scalar(select(WorkModule.id)) is None
    # The real admin is untouched.
    assert db.get(User, admin.id).status == "active"
