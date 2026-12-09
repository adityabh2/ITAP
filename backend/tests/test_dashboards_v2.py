"""Action dashboards: /dashboard/overview (admin and manager scope) and the employee insights on /dashboard/me."""
from datetime import timedelta

from app.core import clock
from sqlalchemy import select

from app.models import AuditLog, EmailNotificationJob, JobRun, Question

from .conftest import ist


def _sit(f, user, inst_id, answer_idx: int | None):
    """Start, optionally answer the first question with option `answer_idx`, and submit."""
    st = f.api("POST", f"/exams/{inst_id}/start", user, 200).json()
    hdr = {"X-Exam-Session": st["session_token"]}
    if answer_idx is not None:
        q = st["questions"][0]
        f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", user, 200, headers=hdr,
              json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][answer_idx]["id"]]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", user, 200, headers=hdr)
    return st["attempt"]["id"]


def _setup(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    devops = f.api("POST", "/departments", admin, 201, json={"name": "DevOps"}).json()
    qa = f.api("POST", "/departments", admin, 201, json={"name": "QA"}).json()
    linux = f.api("POST", "/skills", admin, 201, json={"name": "Linux", "department_requirements": [
        {"department_id": devops["id"], "required_level": 4}]}).json()
    lead = f.user("lead@test.local", "Dept Head", roles=("department_head",), department_id=devops["id"])
    f.api("PUT", f"/departments/{devops['id']}", admin, 200, json={"name": "DevOps", "head_user_id": lead.id})
    emp = f.user("dev@test.local", "Dev Employee", department_id=devops["id"], manager_id=lead.id)
    tester = f.user("qa@test.local", "QA Employee", department_id=qa["id"])
    return dict(devops=devops, qa=qa, linux=linux, lead=lead, emp=emp, tester=tester)


def test_overview_permissions_and_admin_attention(f, admin, db):
    o = _setup(f, admin, db)
    f.api("GET", "/dashboard/overview", o["emp"], 403)
    out = f.api("GET", "/dashboard/overview", admin, 200).json()
    assert out["scope"] == "organization" and out["employees"] >= 3
    assert out["attention"] == [] and out["automation"] == {"failing_jobs": [], "failures_24h": 0}
    assert out["email"]["failed"] == 0 and out["allocation_shortages"] == []

    # A unique-paper session that cannot give a late joiner a paper.
    qids = [f.question(admin, f"Unique {i}", ["Yes", "No"], [0], skill_id=o["linux"]["id"])["id"] for i in range(2)]
    diff = db.get(Question, qids[0]).difficulty
    a = f.api("POST", "/assessments", admin, 201, json={
        "name": "Unique check", "settings": {"duration_minutes": 10, "paper_mode": "unique", "reminders_minutes": [],
                                             "blueprint": [{"difficulty": diff, "count": 1}]},
        "targets": {"user_ids": [o["emp"].id, o["tester"].id]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    inst = f.schedule_once(admin, a["id"], "2026-12-09T10:00", 60)
    f.api("POST", f"/instances/{inst['id']}/assign", admin, 200, json={"user_ids": [o["lead"].id]})
    # An assessment whose last validation failed, a failing job and a failed e-mail.
    bad = f.api("POST", "/assessments", admin, 201, json={
        "name": "Too big", "settings": {"blueprint": [{"difficulty": diff, "count": 50}], "reminders_minutes": []},
        "targets": {"user_ids": [o["emp"].id]}}).json()
    f.api("POST", f"/assessments/{bad['id']}/validate", admin, 409)
    now = clock.now()
    db.add_all([JobRun(job="send_emails", started_at=now - timedelta(minutes=3), status="failed", error="SMTP down"),
                JobRun(job="evaluate_attempts", started_at=now - timedelta(hours=2), status="failed", error="old"),
                JobRun(job="evaluate_attempts", started_at=now - timedelta(minutes=1), status="ok", processed=1),
                EmailNotificationJob(dedupe_key="k", template_code="task_due", to_email="a@test.local",
                                     send_after=now - timedelta(hours=1), status="failed")])
    db.commit()

    out = f.api("GET", "/dashboard/overview", admin, 200).json()
    keys = {i["key"]: i for i in out["attention"]}
    assert keys[f"shortage:{inst['id']}"]["count"] == 1 and keys[f"shortage:{inst['id']}"]["link"] == f"/admin/instances/{inst['id']}"
    assert keys[f"validation:{bad['id']}"]["link"] == f"/admin/assessments/{bad['id']}"
    # Only the job whose latest run failed is "failing"; a later success clears an older failure.
    assert [j["job"] for j in out["automation"]["failing_jobs"]] == ["send_emails"]
    assert "job:send_emails" in keys and "job:evaluate_attempts" not in keys
    assert keys["email:failed"]["count"] == 1 and keys["email:failed"]["link"] == "/admin/system/email"
    assert out["attention"][0]["severity"] == "high"
    up = {s["instance_id"]: s for s in out["sessions"]["upcoming"]}
    assert up[inst["id"]]["assigned"] == 3 and up[inst["id"]]["missing_papers"] == 1
    assert out["skill_gaps"][0]["skill"] == "Linux" and out["skill_gaps"][0]["employees"] == 2
    gaps = {d["department"]: d for d in out["departments_with_gaps"]}
    assert gaps["DevOps"]["employees_with_gaps"] == 2 and gaps["DevOps"]["link"] == f"/admin/departments/{o['devops']['id']}"
    assert "QA" not in gaps


def test_manager_sees_only_their_team(f, admin, db):
    o = _setup(f, admin, db)
    qid = f.question(admin, "Is Linux a kernel?", ["Yes", "No"], [0])["id"]
    a = f.assessment(admin, [qid], [o["emp"].id, o["tester"].id], pass_percentage=50)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 120)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    _sit(f, o["emp"], inst["id"], 1)      # wrong: fails
    _sit(f, o["tester"], inst["id"], 0)   # right: passes

    out = f.api("GET", "/dashboard/overview", o["lead"], 200).json()
    assert out["scope"] == "team" and out["employees"] == 1
    assert out["automation"] is None and out["email"] is None  # organization-wide queues are not shown to managers
    people = {p["name"]: p for p in out["people_attention"]}
    assert set(people) == {"Dev Employee"}
    codes = {r["code"] for r in people["Dev Employee"]["reasons"]}
    assert {"failed", "skill_gap"} <= codes
    assert out["people_attention"][0]["link"] == f"/admin/employees/{o['emp'].id}"
    assert {d["department"] for d in out["departments_with_gaps"]} == {"DevOps"}
    assert "monthly_reviews" in out["reviews"] and "plans_to_approve" in out["reviews"]
    assert out["sessions"] is not None  # department heads hold assessments.results
    for s in out["sessions"]["running"] + out["sessions"]["upcoming"]:
        assert s["assigned"] <= 1  # only their own people are counted

    # Improvement: a low score earlier, a passing score recently.
    a2 = f.assessment(admin, [qid], [o["emp"].id], pass_percentage=50)
    inst2 = f.schedule_once(admin, a2["id"], "2027-01-25T10:00", 120)
    clock.set_now(ist(2027, 1, 25, 10, 5))
    _sit(f, o["emp"], inst2["id"], 0)
    out = f.api("GET", "/dashboard/overview", o["lead"], 200).json()
    assert [p["name"] for p in out["improving"]] == ["Dev Employee"] and out["improving"][0]["change"] == 100.0


def test_my_dashboard_insights(f, admin, db):
    o = _setup(f, admin, db)
    q1 = f.question(admin, "Linux q1", ["A", "B"], [0], skill_id=o["linux"]["id"])["id"]
    q2 = f.question(admin, "Linux q2", ["A", "B"], [0], skill_id=o["linux"]["id"])["id"]
    a = f.assessment(admin, [q1, q2], [o["emp"].id], pass_percentage=50)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 120)
    empty = f.api("GET", "/dashboard/me", o["emp"], 200).json()
    assert empty["results"]["evaluated"] == 0 and empty["weak_skills"] == []
    clock.set_now(ist(2026, 12, 7, 10, 5))
    _sit(f, o["emp"], inst["id"], None)  # nothing answered: 0%
    me = f.api("GET", "/dashboard/me", o["emp"], 200).json()
    assert me["results"]["evaluated"] == 1 and me["results"]["pass_rate_pct"] == 0.0
    assert me["weak_skills"] == [{"skill_id": o["linux"]["id"], "skill": "Linux", "percentage": 0.0, "questions": 2}]
    # Results held back by the publication policy are not used.
    a2 = f.assessment(admin, [q1, q2], [o["tester"].id], result_policy="manual")
    inst2 = f.schedule_once(admin, a2["id"], "2026-12-07T10:30", 60)
    clock.set_now(ist(2026, 12, 7, 10, 35))
    _sit(f, o["tester"], inst2["id"], None)
    assert f.api("GET", "/dashboard/me", o["tester"], 200).json()["results"]["evaluated"] == 0


def test_question_reports_respect_department_scope(f, admin, db):
    """A department head's question statistics come only from their department's attempts, in every format."""
    o = _setup(f, admin, db)
    q_dev = f.question(admin, "Only DevOps sat this", ["A", "B"], [0])["id"]
    q_qa = f.question(admin, "Only QA sat this", ["A", "B"], [0])["id"]
    a1 = f.assessment(admin, [q_dev], [o["emp"].id])
    a2 = f.assessment(admin, [q_qa], [o["tester"].id])
    i1 = f.schedule_once(admin, a1["id"], "2026-12-07T10:00", 120)
    i2 = f.schedule_once(admin, a2["id"], "2026-12-07T10:00", 120)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    _sit(f, o["emp"], i1["id"], 0)
    _sit(f, o["tester"], i2["id"], 1)
    window = {"start": "2026-12-01T00:00:00Z", "end": "2026-12-31T00:00:00Z"}
    for kind in ("question_quality", "answer_correctness", "question_difficulty"):
        params = window if kind != "question_quality" else {}
        org = {r[0] for r in f.api("GET", f"/reports/{kind}", admin, 200, params=params).json()["rows"]}
        assert {q_dev, q_qa} <= org, kind
        head = {r[0] for r in f.api("GET", f"/reports/{kind}", o["lead"], 200, params=params).json()["rows"]}
        assert head == {q_dev}, kind
        csv_text = f.api("GET", f"/reports/{kind}", o["lead"], 200, params={**params, "format": "csv"}).content.decode("utf-8-sig")
        assert "Only DevOps sat this" in csv_text and "Only QA sat this" not in csv_text
    # An organization-wide caller filtering by department gets that department only.
    filt = {r[0] for r in f.api("GET", "/reports/question_quality", admin, 200,
                                 params={"department_id": o["qa"]["id"]}).json()["rows"]}
    assert filt == {q_qa}
    mods = f.api("GET", "/reports/module_wise", o["lead"], 200, params=window).json()["rows"]
    assert sum(r[3] for r in mods) == 1  # one question served, in DevOps only
    # Every file export is audited with the report, format, filters and row count; JSON views are not.
    exports = [a for a in db.scalars(select(AuditLog).where(AuditLog.action == "report.export"))]
    assert len(exports) == 3 and all(a.actor_id == o["lead"].id for a in exports)
    last = exports[-1]
    payload = last.new_values if hasattr(last, "new_values") else last.new
    assert payload["report"] == "question_difficulty" and payload["format"] == "csv" and payload["rows"] == 1
    assert payload["filters"]["start"].startswith("2026-12-01")
