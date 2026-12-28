"""Reports v2, department intelligence, reviewer dashboard, list pagination and role display names."""
import csv
import io
from datetime import datetime, timedelta, timezone

import pytest

from app.core import clock
from app.models import JobRun, Question, ReviewQueueItem
from app.modules.reports import extra_reports, service as report_service
from app.modules.reports.analytics import adjusted_score, difficulty_ratios

from .test_performance_v2 import _no_ai, approve_and_publish, cycle, goal, org  # noqa: F401

FORMATS = ["csv", "xlsx", "pdf"]


@pytest.fixture()
def data(f, admin, org, db):  # noqa: F811
    goal(f, org, "2026-10-01", "2026-10-28", 60)
    _, revs = cycle(f, admin, org, "2026-10")
    approve_and_publish(f, org["lead"], revs[org["emp"].id])
    f.api("POST", "/work-items", org["lead"], 201, json={"title": "Patch servers", "assignee_id": org["emp"].id})
    now = clock.now()
    db.add(JobRun(job="evaluate_attempts", started_at=now - timedelta(minutes=5), finished_at=now - timedelta(minutes=4),
                  status="ok", processed=3))
    db.add(JobRun(job="send_emails", started_at=now - timedelta(minutes=2), finished_at=now - timedelta(minutes=2),
                  status="failed", processed=0, error="SMTP timeout"))
    db.commit()
    return org


# ---------------------------------------------------------------- reports

def test_all_spec_reports_are_listed_with_filters(f, admin, data):
    listed = {r["key"]: r for r in f.api("GET", "/reports", admin, 200).json()}
    for k in extra_reports.REPORTS:
        assert k in listed
    assert len(listed) >= 25
    assert "skill_id" in listed["skills_matrix"]["filters"]
    assert {"module_id", "assessment_id"} <= set(listed["answer_correctness"]["filters"])


@pytest.mark.parametrize("kind", list(report_service.REPORTS))
@pytest.mark.parametrize("fmt", FORMATS)
def test_every_report_exports_in_every_format_with_filters(f, admin, data, kind, fmt):
    filters = report_service.REPORT_FILTERS[kind]
    values = {"start": "2026-09-01T00:00:00Z", "end": "2026-11-30T00:00:00Z",
              "department_id": data["devops"]["id"], "skill_id": data["linux"]["id"], "module_id": 1,
              "assessment_id": 1, "month": "2026-10"}
    params = {k: v for k, v in values.items() if k in filters}
    r = f.api("GET", f"/reports/{kind}", admin, 200, params={"format": fmt, **params})
    assert r.headers["content-disposition"].endswith(f'.{fmt}"')
    if fmt == "csv":
        header = next(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
        assert header == f.api("GET", f"/reports/{kind}", admin, 200, params=params).json()["columns"]
    elif fmt == "xlsx":
        assert r.content[:2] == b"PK"
    else:
        assert r.content[:4] == b"%PDF"


def test_report_filters_and_content(f, admin, data):
    rows = f.api("GET", "/reports/skills_matrix", admin, 200, params={"skill_id": data["linux"]["id"]}).json()["rows"]
    assert rows and {r[2] for r in rows} == {"Linux"}
    perf = f.api("GET", "/reports/employee_monthly_performance", admin, 200, params={"month": "2026-10"}).json()
    dev_row = next(r for r in perf["rows"] if r[1] == "Dev Employee")
    assert {r[0] for r in perf["rows"]} == {"2026-10"} and dev_row[6] == 60.0  # goals component
    jobs = f.api("GET", "/reports/automation_execution", admin, 200,
                 params={"start": "2026-11-19T00:00:00Z", "end": "2026-11-21T00:00:00Z"}).json()
    assert [r[0] for r in jobs["rows"]] == ["send_emails", "evaluate_attempts"] and jobs["rows"][0][8] == "SMTP timeout"
    # Department-scoped managers cannot read the organization-wide automation log.
    f.api("GET", "/reports/automation_execution", data["lead"], 403)
    dept = f.api("GET", "/reports/department_performance", data["lead"], 200).json()
    assert [r[0] for r in dept["rows"]] == ["DevOps"]  # scoped to the head's department


def test_large_csv_is_streamed(f, admin, data, monkeypatch):
    monkeypatch.setattr(report_service, "STREAM_THRESHOLD", 0)
    r = f.api("GET", "/reports/employees", admin, 200, params={"format": "csv"})
    lines = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert lines[0][0] == "Employee ID" and len(lines) == 5  # header + 4 people


def test_question_difficulty_classification():
    assert extra_reports.observed_difficulty(80, 5) == "easy"
    assert extra_reports.observed_difficulty(30, 5) == "hard"
    assert extra_reports.observed_difficulty(60, 5) == "medium"
    assert extra_reports.observed_difficulty(90, 2) == "Not enough data"


# ---------------------------------------------------------------- department intelligence

def test_difficulty_normalisation_is_fair():
    # Org: easy questions answered 90%, hard 40%. Dept A sat only hard papers and scored 50% (better than expected);
    # dept B sat only easy papers and scored 85% (worse than expected). Raw scores favour B; adjusted favour A.
    a = [{"user_id": 1, "difficulty": "hard", "earned": 5, "marks": 10}]
    b = [{"user_id": 2, "difficulty": "easy", "earned": 8.5, "marks": 10}]
    others = [{"user_id": 3, "difficulty": "hard", "earned": 3, "marks": 10},
              {"user_id": 4, "difficulty": "easy", "earned": 9.5, "marks": 10}]
    ratios, org_ratio = difficulty_ratios(a + b + others)
    assert ratios == {"hard": 0.4, "easy": 0.9}
    sa, sb = adjusted_score(a, ratios, org_ratio), adjusted_score(b, ratios, org_ratio)
    assert sa["raw_pct"] < sb["raw_pct"] and sa["adjusted_pct"] > sb["adjusted_pct"]
    assert sa["difficulty_mix"] == {"hard": 100.0}
    neutral = adjusted_score(others, ratios, org_ratio)
    assert neutral["adjusted_pct"] == pytest.approx(org_ratio * 100 * (12.5 / 20) / ((0.4 * 10 + 0.9 * 10) / 20), abs=0.1)


def test_department_comparison_endpoint(f, admin, data):
    out = f.api("GET", "/dashboard/departments/comparison", admin, 200).json()
    assert "difficulty" in out["method"].lower()
    depts = {d["department"]: d for d in out["departments"]}
    assert {"DevOps", "Testing / QA"} <= set(depts)
    dev = depts["DevOps"]
    for key in ("participation_pct", "adjusted_pct", "average_monthly_rating", "strongest_skills", "weakest_skills",
                "skill_gap_distribution", "improvement_trend", "pending_assessments", "training_requirements"):
        assert key in dev
    assert dev["employees"] == 2 and dev["average_monthly_rating"] is not None
    assert {t["skill"] for t in dev["training_requirements"]} == {"AWS", "Linux"}
    assert len(dev["improvement_trend"]) == 6
    lead_view = f.api("GET", "/dashboard/departments/comparison", data["lead"], 200).json()
    assert [d["department"] for d in lead_view["departments"]] == ["DevOps"]
    f.api("GET", "/dashboard/departments/comparison", data["emp"], 403)


def test_department_dashboard_has_matrix_trends_and_plans(f, admin, data):
    d = f.api("GET", f"/dashboard/department/{data['devops']['id']}", admin, 200).json()
    assert d["skill_matrix"]["skills"] == ["AWS", "Linux"]
    emp_row = next(r for r in d["skill_matrix"]["rows"] if r["name"] == "Dev Employee")
    assert emp_row["levels"]["Linux"] == {"current": None, "required": 4, "gap": 4}
    assert len(d["rating_trend"]) == 6 and len(d["assessment_trend"]) == 6
    assert d["development_plans"] and d["development_plans"][0]["status"] == "recommended"


# ---------------------------------------------------------------- reviewer dashboard

def test_reviewer_dashboard_scoping(f, admin, org):  # noqa: F811
    _, revs = cycle(f, admin, org, "2026-11", scope="organization")
    for uid in (org["emp"].id, org["tester"].id):
        f.api("PUT", f"/performance/reviews/{revs[uid]}/manager", admin, 200, json={"feedback": "ok", "submit": True})
    f.api("GET", "/dashboard/reviewer", org["emp"], 403)
    lead = f.api("GET", "/dashboard/reviewer", org["lead"], 200).json()
    assert [x["employee"] for x in lead["awaiting_approval"]] == ["Dev Employee"]  # not the QA employee
    assert lead["result_reviews"] == [] and lead["counts"]["awaiting_approval"] == 1
    whole = f.api("GET", "/dashboard/reviewer", admin, 200).json()
    assert {x["employee"] for x in whole["awaiting_approval"]} >= {"Dev Employee", "QA Employee"}
    reviewer = f.user("rev@test.local", "Exam Reviewer", roles=("exam_reviewer",))
    r = f.api("GET", "/dashboard/reviewer", reviewer, 200).json()
    assert r["awaiting_approval"] == [] and r["awaiting_review"] == []
    rid = revs[org["emp"].id]
    m = f.api("GET", f"/performance/reviews/{rid}", org["lead"], 200).json()
    f.api("POST", f"/performance/reviews/{rid}/approve", org["lead"], 200, json={"final_rating": m["calculated_rating"] or 3,
                                                                                 "justification": "No evidence yet"})
    hist = f.api("GET", "/dashboard/reviewer", org["lead"], 200).json()["history"]
    assert hist and hist[0]["kind"] == "monthly_review" and "approved" in hist[0]["title"]


def test_reviewer_dashboard_question_reviews_and_disputes(f, admin, org, db):  # noqa: F811
    draft = Question(qtype="single", title="Draft question awaiting approval", status="draft", fingerprint="fp-draft")
    live = Question(qtype="single", title="Live question with a wrong key", status="active", fingerprint="fp-live")
    db.add_all([draft, live])
    db.flush()
    reviewer = f.user("rev@test.local", "Exam Reviewer", roles=("exam_reviewer",))
    db.add(ReviewQueueItem(item_type="question_dispute", question_id=live.id, raised_by=org["emp"].id,
                           summary="Option B is also correct", assigned_to=reviewer.id))
    db.add(ReviewQueueItem(item_type="scoring", summary="Score check", assigned_to=reviewer.id))
    db.add(ReviewQueueItem(item_type="scoring", summary="Not assigned to anyone"))
    db.commit()
    # Assessment Reviewers see only the cases assigned to them, and never the organization-wide question bank.
    d = f.api("GET", "/dashboard/reviewer", reviewer, 200).json()
    assert [x["question"] for x in d["answer_key_disputes"]] == ["Live question with a wrong key"]
    assert d["answer_key_disputes"][0]["raised_by"] == "Dev Employee"
    assert [x["summary"] for x in d["result_reviews"]] == ["Score check"]  # disputes are listed separately
    assert d["question_reviews"] == [] and d["can_assign"] is False
    assert d["counts"]["answer_key_disputes"] == 1
    # Organization-wide reviewers see everything, including unassigned cases and draft questions, and may assign.
    whole = f.api("GET", "/dashboard/reviewer", admin, 200).json()
    assert {x["summary"] for x in whole["result_reviews"]} == {"Score check", "Not assigned to anyone"}
    assert [x["title"] for x in whole["question_reviews"] if x["reason"] == "draft"] == ["Draft question awaiting approval"]
    assert whole["can_assign"] is True
    # A department-scoped manager sees neither the org-wide question bank nor disputes outside their scope.
    lead = f.api("GET", "/dashboard/reviewer", org["lead"], 200).json()
    assert lead["question_reviews"] == [] and lead["answer_key_disputes"] == []


def test_employee_development_progress_report(f, admin, org):  # noqa: F811
    plan = f.api("POST", "/development/plans", org["lead"], 201, json={"user_id": org["emp"].id, "title": "Linux depth"}).json()
    f.api("POST", f"/development/plans/{plan['id']}/activities", org["lead"], 201, json={
        "skill_id": org["linux"]["id"], "activity_type": "learning", "title": "LFCS course", "target_level": 4,
        "due_date": "2026-11-10", "reassessment_date": "2026-12-01", "milestones": ["Module 1", "Module 2"]})
    out = f.api("GET", "/reports/employee_development_progress", admin, 200,
                params={"skill_id": org["linux"]["id"]}).json()
    row = dict(zip(out["columns"], out["rows"][0]))
    assert row["Employee"] == "Dev Employee" and row["Skill"] == "Linux" and row["Overdue"] == "Yes"
    assert row["Milestones done"] == "0/2" and row["% complete"] == 0 and row["Reassessment date"] == "2026-12-01"
    assert f.api("GET", "/reports/employee_development_progress", admin, 200,
                 params={"skill_id": org["aws"]["id"]}).json()["rows"] == []


# ---------------------------------------------------------------- pagination & roles

def test_list_pagination_shapes_search_and_sort(f, admin, org):  # noqa: F811
    lead, emp = org["lead"], org["emp"]
    for t in ("Beta task", "Alpha task", "Gamma task"):
        f.api("POST", "/work-items", lead, 201, json={"title": t, "assignee_id": emp.id})
    page = f.api("GET", "/work-items", lead, 200, params={"page": 1, "page_size": 2, "sort": "title"}).json()
    assert set(page) >= {"items", "total", "page", "page_size"} and page["total"] == 3
    assert [w["title"] for w in page["items"]] == ["Alpha task", "Beta task"]
    desc = f.api("GET", "/work-items", lead, 200, params={"page": 1, "page_size": 10, "sort": "-title"}).json()
    assert desc["items"][0]["title"] == "Gamma task"
    assert f.api("GET", "/work-items", lead, 200, params={"page": 1, "q": "gam"}).json()["total"] == 1
    assert isinstance(f.api("GET", "/work-items", lead, 200).json(), list)  # unpaged shape unchanged
    for t in ("Zeta goal", "Eta goal"):
        f.api("POST", "/goals", lead, 201, json={"title": t, "user_id": emp.id, "start_date": "2026-11-01", "due_date": "2026-11-30"})
    g = f.api("GET", "/goals", lead, 200, params={"page": 1, "page_size": 1, "sort": "title"}).json()
    assert g["total"] == 2 and g["items"][0]["title"] == "Eta goal"
    assert f.api("GET", "/goals", lead, 200, params={"page": 1, "q": "zeta"}).json()["total"] == 1
    for t in ("Linux depth", "AWS depth"):
        f.api("POST", "/development/plans", lead, 201, json={"user_id": emp.id, "title": t})
    d = f.api("GET", "/development/plans", lead, 200, params={"page": 1, "page_size": 1, "sort": "title"}).json()
    assert d["total"] == 2 and d["page_size"] == 1 and d["items"][0]["title"] == "AWS depth"
    assert d["status_counts"] == {"active": 2}
    assert f.api("GET", "/development/plans", lead, 200, params={"page": 1, "q": "dev employee"}).json()["total"] == 2
    assert f.api("GET", "/development/plans", lead, 200, params={"page": 1, "status": "completed"}).json()["total"] == 0


def test_role_display_names(f, admin):
    names = {r["code"]: r["name"] for r in f.api("GET", "/roles", admin, 200).json()}
    assert names["super_admin"] == "Super Administrator" and names["org_admin"] == "Administrator"
    assert names["department_head"] == "Department Head" and names["team_lead"] == "Manager"
    assert names["exam_reviewer"] == "Reviewer / Proctor" and names["employee"] == "Employee"
    assert names["assessment_manager"] == "Examination Administrator" and names["performance_reviewer"] == "Performance Reviewer"


def test_clock_is_reset():
    assert clock.now() <= datetime.now(timezone.utc) + timedelta(seconds=5)
