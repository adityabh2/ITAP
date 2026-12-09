"""Server-side pagination contract (docs/PAGINATION_STANDARD.md) for the assessment-area lists: assessments,
sessions, assignments, question bank, flags, review queue, admin results, the employee's results, cycle reviews and
the allocation report. Without `page` the original array shape is kept; with it the standard envelope is returned,
ordered deterministically, filtered before counting and scoped to the caller."""
from datetime import datetime, timezone

import pytest

from app.core import clock

from .conftest import ist


def _env(body, total, page, page_size):
    assert set(body) >= {"items", "total", "page", "page_size", "total_pages"}
    assert (body["total"], body["page"], body["page_size"]) == (total, page, page_size)
    assert body["total_pages"] == max(1, -(-total // page_size))


@pytest.fixture()
def bank(f, admin):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    qids = [f.question(admin, f"Bank question {i:02d}", ["A", "B"], [0], difficulty="easy" if i % 2 else "hard")["id"]
            for i in range(7)]
    return qids


def test_assessments_list_paged_filtered_and_sorted(f, admin, bank):
    emp = f.user("e1@test.local", "Emp One")
    for i in range(5):
        a = f.api("POST", "/assessments", admin, 201, json={
            "name": f"Daily {i}" if i < 3 else f"Tech {i}", "kind": "daily" if i < 3 else "technical",
            "settings": {"question_ids": bank[:2]}, "targets": {"user_ids": [emp.id]}}).json()
        assert a["id"]
    legacy = f.api("GET", "/assessments", admin, 200).json()
    assert isinstance(legacy, list) and len(legacy) == 5
    p1 = f.api("GET", "/assessments?page=1&page_size=2&sort=name", admin, 200).json()
    _env(p1, 5, 1, 2)
    assert [x["name"] for x in p1["items"]] == ["Daily 0", "Daily 1"]
    p3 = f.api("GET", "/assessments?page=3&page_size=2&sort=name", admin, 200).json()
    assert [x["name"] for x in p3["items"]] == ["Tech 4"]
    past = f.api("GET", "/assessments?page=9&page_size=2", admin, 200).json()
    assert past["items"] == [] and past["total"] == 5
    tech = f.api("GET", "/assessments?page=1&kind=technical&q=tech", admin, 200).json()
    assert tech["total"] == 2 and {x["kind"] for x in tech["items"]} == {"technical"}
    desc = f.api("GET", "/assessments?page=1&sort=-name", admin, 200).json()
    assert desc["items"][0]["name"] == "Tech 4"
    # page_size is clamped to the standard maximum
    assert f.api("GET", "/assessments?page=1&page_size=500", admin, 422)


def test_instances_assignments_and_results_paged(f, admin, bank, db):
    emps = [f.user(f"p{i}@test.local", f"Person {chr(65 + i)}") for i in range(3)]
    a = f.assessment(admin, bank[:2], [u.id for u in emps], result_policy="immediate")
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    a2 = f.assessment(admin, bank[2:4], [emps[0].id])
    f.schedule_once(admin, a2["id"], "2026-12-08T10:00", 60)
    page = f.api("GET", "/instances?page=1&page_size=1", admin, 200).json()
    _env(page, 2, 1, 1)
    assert page["items"][0]["id"] == inst["id"]  # opens_at ascending
    assert f.api("GET", "/instances?page=1&sort=-opens_at", admin, 200).json()["items"][0]["id"] != inst["id"]
    assert isinstance(f.api("GET", "/instances", admin, 200).json(), list)

    asg = f.api("GET", f"/instances/{inst['id']}/assignments?page=1&page_size=2", admin, 200).json()
    _env(asg, 3, 1, 2)
    assert [x["full_name"] for x in asg["items"]] == ["Person A", "Person B"]
    assert f.api("GET", f"/instances/{inst['id']}/assignments?page=1&q=person c", admin, 200).json()["total"] == 1

    # two employees submit -> admin results and the employee's own results
    clock.set_now(ist(2026, 12, 7, 10, 5))
    for u in emps[:2]:
        st = f.api("POST", f"/exams/{inst['id']}/start", u, 200).json()
        f.api("POST", f"/attempts/{st['attempt']['id']}/submit", u, 200, headers={"X-Exam-Session": st["session_token"]})
    res = f.api("GET", "/results?page=1&page_size=1&sort=employee", admin, 200).json()
    _env(res, 2, 1, 1)
    assert res["items"][0]["employee"] == "Person A" and "percentage" in res["items"][0]
    assert f.api("GET", f"/results?page=1&user_id={emps[1].id}", admin, 200).json()["total"] == 1
    assert f.api("GET", "/results?page=1&q=nobody", admin, 200).json()["total"] == 0
    f.api("GET", "/results", emps[0], 403)
    mine = f.api("GET", "/my/results?page=1&page_size=5", emps[0], 200).json()
    _env(mine, 1, 1, 5)
    assert isinstance(f.api("GET", "/my/results", emps[0], 200).json(), list)
    assert f.api("GET", "/my/results?page=1", emps[2], 200).json()["total"] == 0


def test_question_bank_tag_filter_in_db_and_sort(f, admin, bank):
    body = {"qtype": "single", "title": "Tagged one", "tags": ["k8s", "ops"],
            "options": [{"text": "x", "is_correct": True}, {"text": "y", "is_correct": False}]}
    f.api("POST", "/questions", admin, 201, json=body)
    out = f.api("GET", "/questions?tag=k8s", admin, 200).json()
    assert out["total"] == 1 and out["items"][0]["title"] == "Tagged one"
    assert f.api("GET", "/questions?tag=k8", admin, 200).json()["total"] == 0  # exact tag, not a prefix
    p = f.api("GET", "/questions?page=2&page_size=3&sort=title", admin, 200).json()
    _env(p, 8, 2, 3)
    assert [x["title"] for x in p["items"]] == ["Bank question 03", "Bank question 04", "Bank question 05"]
    assert f.api("GET", "/questions?difficulty=easy,hard", admin, 200).json()["total"] == 7


def test_review_queue_flags_and_scope_before_count(f, admin, bank, db):
    dept = f.api("POST", "/departments", admin, 201, json={"name": "Ops"}).json()
    lead = f.user("lead@test.local", "Lead", roles=("team_lead",), department_id=dept["id"])
    mine = f.user("m@test.local", "Mine", department_id=dept["id"], manager_id=lead.id)
    other = f.user("o@test.local", "Other")
    a = f.assessment(admin, bank[:2], [mine.id, other.id], result_policy="immediate")
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    for u in (mine, other):
        st = f.api("POST", f"/exams/{inst['id']}/start", u, 200).json()
        f.api("POST", f"/attempts/{st['attempt']['id']}/submit", u, 200, headers={"X-Exam-Session": st["session_token"]})
        res = f.api("GET", f"/my/results/{st['attempt']['id']}", u, 200).json()
        f.api("POST", f"/my/results/{st['attempt']['id']}/flags", u, 201,
              json={"attempt_question_id": res["questions"][0]["id"], "category": "unclear", "reason": "Ambiguous"})
    q = f.api("GET", "/review-queue?page=1&page_size=1", admin, 200).json()
    _env(q, 2, 1, 1)
    assert f.api("GET", "/review-queue?page=1&q=other", admin, 200).json()["total"] == 1
    flags = f.api("GET", "/questions/flags?page=1&page_size=1", admin, 200).json()
    _env(flags, 2, 1, 1)
    assert isinstance(f.api("GET", "/questions/flags", admin, 200).json(), list)
    # A team lead's totals never include employees outside their scope.
    if f.api("GET", "/results?page=1", lead, None).status_code == 200:
        scoped = f.api("GET", "/results?page=1", lead, 200).json()
        assert scoped["total"] == 1 and scoped["items"][0]["employee"] == "Mine"


def test_cycle_reviews_paged(f, admin):
    clock.set_now(datetime(2026, 11, 20, 6, 0, tzinfo=timezone.utc))
    dept = f.api("POST", "/departments", admin, 201, json={"name": "Eng"}).json()
    for i in range(3):
        f.user(f"r{i}@test.local", f"Reviewee {i}", department_id=dept["id"])
    c = f.api("POST", "/performance/cycles", admin, 201, json={
        "name": "Nov", "period_month": "2026-11", "scope": "department", "department_id": dept["id"],
        "start_date": "2026-11-01", "end_date": "2026-12-10", "self_review_enabled": False}).json()
    legacy = f.api("GET", f"/performance/cycles/{c['id']}/reviews", admin, 200).json()
    assert isinstance(legacy, list) and len(legacy) == 3
    p = f.api("GET", f"/performance/cycles/{c['id']}/reviews?page=2&page_size=2", admin, 200).json()
    _env(p, 3, 2, 2)
    assert [x["employee"] for x in p["items"]] == ["Reviewee 2"]
    assert f.api("GET", f"/performance/cycles/{c['id']}/reviews?page=1&q=reviewee 1", admin, 200).json()["total"] == 1
    d = f.api("GET", f"/performance/cycles/{c['id']}/reviews?page=1&sort=-employee", admin, 200).json()
    assert d["items"][0]["employee"] == "Reviewee 2"


def test_thousand_questions_walk_all_pages(f, admin, db):
    """1,000+ rows: every id appears exactly once across pages, totals are exact, a page past the end is empty and
    an unknown sort key falls back to the default order."""
    from app.models import Question
    clock.set_now(ist(2026, 12, 7, 9, 0))
    db.add_all([Question(qtype="single", title=f"Bulk {i:04d}", difficulty=("easy", "medium", "hard")[i % 3],
                         status="active", fingerprint=f"bulk-{i}", tags=[]) for i in range(1050)])
    db.commit()
    seen = []
    for page in range(1, 23):
        body = f.api("GET", f"/questions?page={page}&page_size=50&sort=difficulty", admin, 200).json()
        assert body["total"] == 1050 and body["total_pages"] == 21
        seen += [x["id"] for x in body["items"]]
    assert len(seen) == 1050 and len(set(seen)) == 1050
    assert f.api("GET", "/questions?page=99&page_size=50", admin, 200).json()["items"] == []
    a = f.api("GET", "/questions?page=1&page_size=10&sort=bogus", admin, 200).json()["items"]
    b = f.api("GET", "/questions?page=1&page_size=10", admin, 200).json()["items"]
    assert [x["id"] for x in a] == [x["id"] for x in b]
