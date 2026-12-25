"""People & Onboarding: a resume is read, reviewed and approved, and only then becomes an account with one invitation."""
import io

import pytest
from sqlalchemy import func, select

from app.integrations.storage import evidence as storage
from app.models import (AuditLog, Department, Designation, EmailNotificationJob, EmailProviderSettings, OnboardingRecord, Organization, Resume,
                        ResumeSkill, Skill, User)
from app.modules.onboarding import resumes, service
from app.modules.onboarding.reader import find_skills
from app.modules.question_allocation.profile import topic_skills

RESUME = """Asha Verma
Email: asha.verma@example.org | Phone: +91 98200 12345
Location: Pune

Technical Skills: AWS, Linux, Zabbix monitoring, Kubernetes
Work Experience
Senior DevOps Engineer, Acme Cloud (Jan 2021 - Present)
- Moved services to Kubernetes on AWS
- Looked after CentOS servers
"""


@pytest.fixture()
def hr(f, admin, db):
    org = db.scalar(select(Organization.id))
    dept, desig = Department(organization_id=org, name="Cloud"), Designation(organization_id=org, name="DevOps Engineer")
    db.add_all([dept, desig, *[Skill(name=n) for n in ("AWS", "Linux", "Kubernetes", "Docker")]])
    db.commit()
    return {"user": f.user("hr@test.local", "Hana HR", roles=("hr_manager",)), "dept": dept.id, "desig": desig.id}


def _send(f, who, *files, expect=200, **data):
    return f.api("POST", "/onboarding/resumes", who, expect, files=[("files", (n, io.BytesIO(b), "application/octet-stream")) for n, b in files], data=data).json()


def _ready(f, db, hr, text=RESUME, name="asha.txt"):
    out = _send(f, hr["user"], (name, text.encode()))
    resumes.process_queue(db)
    rid = out["files"][0]["record_id"]
    f.api("PUT", f"/onboarding/records/{rid}", hr["user"], 200, json={"department_id": hr["dept"], "designation_id": hr["desig"]})
    return rid


def test_the_whole_way_from_a_resume_to_a_signed_in_employee(f, db, hr, monkeypatch):
    who = hr["user"]
    monkeypatch.setattr(resumes, "read_soon", lambda: None)  # here the worker reads it, so the steps can be seen one by one
    out = _send(f, who, ("asha.txt", RESUME.encode()))
    assert out["uploaded"] == 1
    rid = out["files"][0]["record_id"]
    assert f.api("GET", f"/onboarding/records/{rid}", who, 200).json()["stage"] == "uploaded"
    assert db.scalar(select(User).where(User.email == "asha.verma@example.org")) is None
    assert resumes.process_queue(db) == 1 and resumes.process_queue(db) == 0

    rec = f.api("GET", f"/onboarding/records/{rid}", who, 200).json()
    assert (rec["stage"], rec["full_name"], rec["email"], rec["phone"]) == ("review", "Asha Verma", "asha.verma@example.org", "+91 98200 12345")
    by = {s["name"]: s for s in rec["resume"]["skills"]}
    assert by["AWS"]["source"] == "explicit" and by["AWS"]["confidence"] == "high" and "Kubernetes on AWS" in by["AWS"]["evidence"]
    assert by["AWS"]["level"] is None and by["AWS"]["status"] == "pending"          # a mention is never a level or an approval
    assert "storage_key" not in str(rec)
    # Not complete: approval is refused and says what is missing.
    r = f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]}).json()
    assert r["submitted"] == 0 and "Department is missing" in r["refused"][0]["reason"]
    f.api("PUT", f"/onboarding/records/{rid}", who, 200, json={"department_id": hr["dept"], "designation_id": hr["desig"], "employee_code": "E-7"})
    rec = f.api("POST", f"/onboarding/records/{rid}/skills/approve-clear", who, 200).json()
    assert {s["name"] for s in rec["resume"]["skills"] if s["status"] == "approved"} == {"AWS", "Kubernetes"}
    assert f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]}).json()["submitted"] == 1
    assert f.api("GET", "/onboarding/records?group=approval", who, 200).json()["total"] == 1

    db.add(EmailProviderSettings(host="mail.test", sender_email="hr@test.local"))
    db.commit()
    out = f.api("POST", "/onboarding/approve", who, 200, json={"ids": [rid]}).json()
    assert (out["approved"], out["accounts_created"], out["failed"]) == (1, 1, [])
    db.expire_all()
    u = db.scalar(select(User).where(User.email == "asha.verma@example.org"))
    assert u.status == "active" and u.must_change_password and u.temp_password_encrypted
    job = db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.user_id == u.id))
    assert job.template_code == "temp_password"

    sent = []
    monkeypatch.setattr("app.integrations.email.smtp.send", lambda cfg, to, subject, body: sent.append((to, body)))
    from app.modules.notifications.service import process_email_queue
    process_email_queue(db)
    assert f.api("GET", f"/onboarding/records/{rid}", who, 200).json()["stage"] == "invited"
    to, body = sent[0]
    password = next(ln.split(": ", 1)[1] for ln in body.splitlines() if ln.startswith("Temporary password"))
    assert to == u.email and "/login" in body
    # The password is in that message only: not in the audit log, nor in anything an HR screen receives.
    assert not any(password in str(a.new_values) for a in db.scalars(select(AuditLog)))
    assert password not in f.api("GET", "/onboarding/records", who, 200).text + f.api("GET", f"/onboarding/records/{rid}", who, 200).text

    login = f.client.post("/api/auth/login", json={"email": u.email, "password": password})
    assert login.status_code == 200, login.text
    assert f.api("GET", f"/onboarding/records/{rid}", who, 200).json()["stage"] == "active"
    db.expire_all()
    from app.modules.expertise.onboarding import missing
    assert missing(db, u.id, set()) == []                                          # nothing is asked a second time
    mine = f.api("GET", "/my/skill-sources", db.get(User, u.id), 200).json()
    assert {s["name"]: s["verified_by_hr"] for s in mine["resume"]}["AWS"] is True and mine["assessed"] == [] and mine["declared"] == []
    ids = {s.name: s.id for s in db.scalars(select(Skill))}
    assert topic_skills(db, [u.id])[u.id] == {ids["AWS"], ids["Kubernetes"]}        # only what HR approved shapes a paper


def test_approving_twice_or_twice_at_once_makes_one_account(f, db, hr):
    rid = _ready(f, db, hr)
    who = hr["user"]
    f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]})
    assert f.api("POST", "/onboarding/approve", who, 200, json={"ids": [rid, rid]}).json()["accounts_created"] == 1
    again = f.api("POST", "/onboarding/approve", who, 200, json={"ids": [rid]}).json()
    assert again["approved"] == 0 and again["refused"]
    assert service.make_account(db, rid) is False and service.make_accounts(db) == 0
    assert db.scalar(select(func.count()).select_from(User).where(User.email == "asha.verma@example.org")) == 1


def test_resending_changes_the_password_and_never_makes_a_second_account(f, db, hr):
    rid = _ready(f, db, hr)
    who = hr["user"]
    f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]})
    f.api("POST", "/onboarding/approve", who, 200, json={"ids": [rid]})
    db.expire_all()
    u = db.scalar(select(User).where(User.email == "asha.verma@example.org"))
    before, people = u.password_hash, db.scalar(select(func.count()).select_from(User))
    f.api("POST", f"/onboarding/records/{rid}/resend", who, 200)
    db.expire_all()
    assert db.get(User, u.id).password_hash != before and db.scalar(select(func.count()).select_from(User)) == people
    jobs = [j.status for j in db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id == u.id).order_by(EmailNotificationJob.id))]
    assert jobs == ["cancelled", "queued"]                                         # the first password never leaves any more
    u = db.get(User, u.id)
    u.must_change_password, u.last_login_at = False, u.created_at
    db.commit()
    f.api("POST", f"/onboarding/records/{rid}/resend", who, 409)                   # they chose their own password


def test_a_failed_invitation_is_shown_and_can_be_sent_again(f, db, hr):
    rid = _ready(f, db, hr)
    who = hr["user"]
    f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]})
    f.api("POST", "/onboarding/approve", who, 200, json={"ids": [rid]})
    job = db.scalar(select(EmailNotificationJob).order_by(EmailNotificationJob.id.desc()))
    job.status, job.last_error = "failed", "Mailbox unavailable"
    db.commit()
    page = f.api("GET", "/onboarding/records?group=failed", who, 200).json()
    assert page["items"][0]["stage"] == "invite_failed" and page["items"][0]["invitation"]["error"] == "Mailbox unavailable"
    assert f.api("POST", f"/onboarding/records/{rid}/resend", who, 200).json()["stage"] == "account_created"


def test_an_account_that_cannot_be_made_is_kept_and_tried_again(f, db, hr, monkeypatch):
    rid = _ready(f, db, hr)
    who = hr["user"]
    f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]})
    with monkeypatch.context() as m:
        m.setattr(service, "new_password", lambda: (_ for _ in ()).throw(RuntimeError("no randomness")))
        out = f.api("POST", "/onboarding/approve", who, 200, json={"ids": [rid]}).json()
    assert out["accounts_created"] == 0 and out["failed"][0]["id"] == rid
    assert db.scalar(select(User).where(User.email == "asha.verma@example.org")) is None    # nothing half made
    assert f.api("GET", f"/onboarding/records/{rid}", who, 200).json()["stage"] == "account_failed"
    assert service.make_accounts(db) == 0                                                   # waits for a person
    assert f.api("POST", f"/onboarding/records/{rid}/create-account", who, 200).json()["stage"] == "account_created"


def test_files_that_cannot_be_read_are_kept_for_manual_entry_and_retry(f, db, hr):
    who = hr["user"]
    out = _send(f, who, ("photo.png", b"\x89PNG"), ("fake.pdf", b"not a pdf"), ("empty.txt", b"   \n "), ("asha.txt", RESUME.encode()),
                ("big.txt", b"a" * (resumes.MAX_BYTES + 5)))
    assert [x["result"] for x in out["files"]] == ["refused", "refused", "uploaded", "uploaded", "refused"]
    assert "10 MB" in out["files"][4]["message"]
    resumes.process_queue(db)
    rid = out["files"][2]["record_id"]
    rec = f.api("GET", f"/onboarding/records/{rid}", who, 200).json()
    assert rec["stage"] == "failed" and rec["resume"]["error"]
    assert f.api("GET", f"/onboarding/records/{rid}/resume", who, 200).content == b"   \n "     # the original is still there
    f.api("POST", f"/onboarding/records/{rid}/read-again", who, 200)
    f.api("POST", f"/onboarding/records/{rid}/read-again", who, 409)                            # one at a time
    resumes.process_queue(db)
    rec = f.api("PUT", f"/onboarding/records/{rid}", who, 200, json={"full_name": "Ben Ortiz", "email": "ben@example.org"}).json()
    assert rec["stage"] == "review"


def test_a_file_that_breaks_the_reader_does_not_stop_the_others(f, db, hr, monkeypatch):
    monkeypatch.setattr(resumes, "read_soon", lambda: None)
    out = _send(f, hr["user"], ("a.txt", RESUME.encode()), ("b.txt", RESUME.replace("asha.verma", "other").encode()))
    real = resumes.read_file
    monkeypatch.setattr(resumes, "read_file", lambda s, r: (_ for _ in ()).throw(RuntimeError("boom")) if r.filename == "a.txt" else real(s, r))
    assert resumes.process_queue(db) == 2
    db.expire_all()
    assert [db.get(OnboardingRecord, x["record_id"]).status for x in out["files"]] == ["failed", "review"]


def test_duplicates_are_reported_and_never_become_a_second_person(f, db, hr):
    who = hr["user"]
    f.user("asha.verma@example.org", "Asha Verma")
    rid = _ready(f, db, hr)
    assert _send(f, who, ("copy.txt", RESUME.encode()))["duplicate"] == 1                       # the same file again
    rec = f.api("GET", f"/onboarding/records/{rid}", who, 200).json()
    assert any(p["kind"] == "duplicate" and p["user_id"] for p in rec["problems"])
    assert f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]}).json()["submitted"] == 0
    people = db.scalar(select(func.count()).select_from(User))
    linked = f.api("POST", f"/onboarding/records/{rid}/link-existing", who, 200).json()          # it is that person's resume
    assert linked["user_id"] and db.scalar(select(func.count()).select_from(User)) == people
    assert f.api("GET", f"/employees/{linked['user_id']}/skill-sources", who, 200).json()["resume"]


def test_an_employee_list_is_matched_with_resumes_and_marks_what_is_missing(f, db, hr):
    who = hr["user"]
    f.user("known@example.org", "Known Person")
    csv = ("full_name,email,employee_code,department,designation\n"
           "Asha Verma,asha.verma@example.org,E-1,Cloud,DevOps Engineer\n"
           "Asha Verma,ASHA.verma@example.org,E-1,Cloud,DevOps Engineer\n"
           "Known Person,known@example.org,,Cloud,DevOps Engineer\n"
           "No Mail,,E-3,Cloud,Astronaut\n"
           ",,,,\n")
    out = f.api("POST", "/onboarding/import", who, 200, files={"file": ("list.csv", csv.encode())}).json()
    assert [r["result"] for r in out["rows"]] == ["added", "duplicate", "duplicate", "incomplete", "failed"]
    assert "Astronaut" in out["rows"][3]["message"] and "e-mail is missing" in out["rows"][3]["message"]
    n = db.scalar(select(func.count()).select_from(OnboardingRecord))
    _send(f, who, ("cv.txt", RESUME.encode()))
    resumes.process_queue(db)                                                                    # finds the waiting row by e-mail
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(OnboardingRecord)) == n
    r = db.scalar(select(OnboardingRecord).where(OnboardingRecord.email == "asha.verma@example.org"))
    assert r.employee_code == "E-1" and r.status == "review" and service.resume_of(db, r) is not None
    # The same list again adds nobody.
    out = f.api("POST", "/onboarding/import", who, 200, files={"file": ("list.csv", csv.encode())}).json()
    assert out["matched"] + out["incomplete"] >= 1 and db.scalar(select(func.count()).select_from(OnboardingRecord)) <= n + 1


def test_unknown_skills_need_a_person_before_they_reach_the_catalogue(f, db, hr):
    who = hr["user"]
    rid = _ready(f, db, hr, RESUME.replace("Zabbix monitoring", "Terraform, Dockers"))
    rec = f.api("GET", f"/onboarding/records/{rid}", who, 200).json()
    tf = next(s for s in rec["resume"]["skills"] if s["name"] == "Terraform")
    assert tf["skill_id"] is None and tf["needs_check"]
    n = db.scalar(select(func.count()).select_from(Skill))
    f.api("PUT", f"/onboarding/records/{rid}/skills/{tf['id']}", who, 409, json={"status": "approved"})
    f.api("PUT", f"/onboarding/records/{rid}/skills/{tf['id']}", who, 200, json={"status": "approved", "add_to_catalogue": True})
    assert db.scalar(select(func.count()).select_from(Skill)) == n + 1
    rid2 = _ready(f, db, hr, RESUME.replace("Zabbix monitoring", "terraform").replace("asha.verma", "ravi"), "ravi.txt")
    assert next(s for s in f.api("GET", f"/onboarding/records/{rid2}", who, 200).json()["resume"]["skills"] if s["name"] == "Terraform")["skill_id"]
    assert db.scalar(select(func.count()).select_from(Skill)) == n + 1


def test_a_decision_on_a_skill_survives_reading_the_file_again(f, db, hr):
    rid = _ready(f, db, hr)
    who = hr["user"]
    aws = next(s for s in f.api("GET", f"/onboarding/records/{rid}", who, 200).json()["resume"]["skills"] if s["name"] == "AWS")
    f.api("PUT", f"/onboarding/records/{rid}/skills/{aws['id']}", who, 200, json={"status": "rejected"})
    f.api("POST", f"/onboarding/records/{rid}/read-again", who, 200)
    resumes.process_queue(db)
    skills = f.api("GET", f"/onboarding/records/{rid}", who, 200).json()["resume"]["skills"]
    assert [s["status"] for s in skills if s["name"] == "AWS"] == ["rejected"]


def test_a_second_person_can_be_required(f, admin, db, hr):
    rid = _ready(f, db, hr)
    f.api("PUT", "/onboarding/rules", hr["user"], 403, json={"second_person": True})
    f.api("PUT", "/onboarding/rules", admin, 200, json={"second_person": True})
    f.api("POST", "/onboarding/submit", hr["user"], 200, json={"ids": [rid]})
    assert "other than" in f.api("POST", "/onboarding/approve", hr["user"], 200, json={"ids": [rid]}).json()["refused"][0]["reason"]
    assert f.api("POST", "/onboarding/approve", admin, 200, json={"ids": [rid]}).json()["accounts_created"] == 1


def test_sending_back_and_rejecting_need_a_reason_and_make_no_account(f, db, hr):
    rid = _ready(f, db, hr)
    who = hr["user"]
    f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]})
    f.api("POST", f"/onboarding/records/{rid}/send-back", who, 422, json={"reason": ""})
    assert f.api("POST", f"/onboarding/records/{rid}/send-back", who, 200, json={"reason": "Wrong department"}).json()["note"] == "Wrong department"
    f.api("POST", "/onboarding/submit", who, 200, json={"ids": [rid]})
    assert f.api("POST", f"/onboarding/records/{rid}/reject", who, 200, json={"reason": "Did not join"}).json()["stage"] == "rejected"
    assert db.scalar(select(User).where(User.email == "asha.verma@example.org")) is None


def test_resumes_are_private_encrypted_and_audited(f, admin, db, hr):
    rid = _ready(f, db, hr)
    row = db.scalar(select(Resume))
    raw = (storage._root() / row.storage_key).read_bytes()
    assert b"Asha" not in raw and storage.get(row.storage_key) == RESUME.encode()
    emp, recruiter = f.user("emp@test.local"), f.user("rec@test.local", roles=("recruiter",))
    head = f.user("head@test.local", roles=("department_head",))
    for who in (emp, recruiter, head):
        for path in (f"/onboarding/records/{rid}", f"/onboarding/records/{rid}/resume", "/onboarding/records", "/onboarding/summary"):
            f.api("GET", path, who, 403)
    f.api("GET", f"/recruitment/resumes/{row.id}", recruiter, 404)                               # not a candidate's file
    res = f.api("GET", f"/onboarding/records/{rid}/resume", hr["user"], 200)
    assert res.headers["content-disposition"].startswith("attachment") and res.headers["cache-control"] == "no-store"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "resume.view")) == 1
    key = row.storage_key
    f.api("DELETE", f"/onboarding/records/{rid}", hr["user"], 200)
    assert not (storage._root() / key).exists() and db.scalar(select(func.count()).select_from(ResumeSkill)) == 0


def test_no_resume_leaves_the_server_unless_the_organisation_says_so(f, admin, db, hr, monkeypatch):
    asked = []

    def fake(text):
        asked.append(text)
        return [{"name": "Kafka", "quote": "Moved services to Kubernetes on AWS", "stated": False}, {"name": "Rust", "quote": "ten years of Rust", "stated": True}]
    monkeypatch.setattr(resumes.ai_provider, "active", lambda: "anthropic")
    monkeypatch.setattr(resumes.resume_ai, "find", fake)
    _ready(f, db, hr)
    assert asked == []
    f.api("PUT", "/onboarding/rules", admin, 200, json={"ai_resumes": True})
    rid = _ready(f, db, hr, RESUME.replace("asha.verma", "asha2"), "two.txt")
    assert len(asked) == 1 and "@" not in asked[0] and "98200" not in asked[0] and "Asha" not in asked[0]
    names = {s["name"]: s for s in f.api("GET", f"/onboarding/records/{rid}", hr["user"], 200).json()["resume"]["skills"]}
    assert names["Kafka"]["source"] == "inferred" and "Rust" not in names                        # an invented quote is dropped


def test_deleting_the_employee_deletes_the_resume(f, admin, db, hr):
    rid = _ready(f, db, hr)
    f.api("POST", "/onboarding/submit", hr["user"], 200, json={"ids": [rid]})
    f.api("POST", "/onboarding/approve", hr["user"], 200, json={"ids": [rid]})
    db.expire_all()
    u = db.scalar(select(User).where(User.email == "asha.verma@example.org"))
    f.api("DELETE", f"/employees/{u.id}", admin, 200, json={"confirm_name": "Asha Verma"})
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Resume)) == 0 and db.get(OnboardingRecord, rid).email is None


def test_the_summary_counts_what_the_lists_show(f, db, hr):
    who = hr["user"]
    _ready(f, db, hr)
    _send(f, who, ("empty.txt", b" "))
    resumes.process_queue(db)
    s = f.api("GET", "/onboarding/summary", who, 200).json()
    assert s["counts"]["review"] == 1 and s["counts"]["failed"] == 1 and s["incomplete"] == 1
    for group in ("review", "failed", "approval", "invited"):
        assert f.api("GET", f"/onboarding/records?group={group}", who, 200).json()["total"] == s["counts"][group]
    assert s["funnel"][0]["people"] == 2 and s["funnel"][1]["people"] == 0


def test_ordinary_words_are_not_taken_for_skills():
    found = {s["name"] for s in find_skills("I sip tea and go hiking. I like to rest and react quickly to basics.", {"SIP": 1, "Go": 2, "REST APIs": 3})}
    assert found <= {"React"} and "SIP" not in found


def test_a_resume_with_any_file_name_can_be_downloaded(f, db, hr):
    rid = _send(f, hr["user"], ("\u0906\u0936\u093e \u201ccv\u201d.txt", RESUME.encode()))["files"][0]["record_id"]
    r = f.api("GET", f"/onboarding/records/{rid}/resume", hr["user"], 200)
    assert r.content == RESUME.encode() and "filename*=UTF-8''" in r.headers["content-disposition"]


def test_why_an_invitation_was_not_sent_is_said_in_words():
    import smtplib

    from app.integrations.email.smtp import reason
    refused = reason(smtplib.SMTPRecipientsRefused({"a@b.org": (550, b"no such mailbox")}))
    assert refused == "The mail server refused a@b.org: no such mailbox (550)"
    assert reason(smtplib.SMTPAuthenticationError(535, b"bad login")) == "The mail server refused the sign-in details: bad login (535)"
    assert reason(ConnectionRefusedError("refused")).startswith("Could not reach the mail server")
    assert reason(RuntimeError("other")) == "other"


def _docx(skills_in_table: bool) -> bytes:
    import docx
    d, out = docx.Document(), io.BytesIO()
    d.add_heading("Ravi Menon", 0)
    d.add_paragraph("ravi.menon@example.org | +91 98200 55555 | Pune")
    d.add_heading("Technical Skills", 1)
    if skills_in_table:
        cells = d.add_table(rows=1, cols=2).rows[0].cells
        cells[0].text, cells[1].text = "Cloud", "AWS, Docker"
    else:
        d.add_paragraph("AWS, Docker")
    d.add_heading("Work Experience", 1)
    d.add_paragraph("Cloud Engineer, Beta Labs (Mar 2020 - Present)")
    d.add_paragraph("Ran Kubernetes clusters for production", style="List Bullet")
    d.save(out)
    return out.getvalue()


def _pdf(two_columns: bool) -> bytes:
    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(595, 842))
    c.setFont("Helvetica-Bold", 20)
    c.drawString(50, 780, "Ravi Menon")
    c.setFont("Helvetica", 10)
    c.drawString(50, 760, "ravi.menon@example.org | +91 98200 55555")
    for i, ln in enumerate(("Technical Skills", "AWS, Docker")):
        c.drawString(50, 720 - 14 * i, ln)
    x, top = (300, 720) if two_columns else (50, 680)
    for i, ln in enumerate(("Work Experience", "Cloud Engineer, Beta Labs (Mar 2020 - Present)", "- Ran Kubernetes clusters for production")):
        c.drawString(x, top - 14 * i, ln)
    c.showPage()
    c.save()
    return out.getvalue()


@pytest.mark.parametrize("name,make,wide", [("a.docx", _docx, False), ("table.docx", _docx, True), ("a.pdf", _pdf, False), ("columns.pdf", _pdf, True)])
def test_word_and_pdf_resumes_are_read(f, db, hr, name, make, wide):
    rid = _send(f, hr["user"], (name, make(wide)))["files"][0]["record_id"]
    resumes.process_queue(db)
    rec = f.api("GET", f"/onboarding/records/{rid}", hr["user"], 200).json()
    assert (rec["full_name"], rec["email"], rec["phone"]) == ("Ravi Menon", "ravi.menon@example.org", "+91 98200 55555")
    assert {"AWS", "Docker", "Kubernetes"} <= {s["name"] for s in rec["resume"]["skills"]}


def test_the_same_details_for_several_people_at_once(f, db, hr):
    who = hr["user"]
    ids = [f.api("POST", "/onboarding/records", who, 201, json={"full_name": f"Person {n}", "email": f"p{n}@example.org"}).json()["id"] for n in range(3)]
    done = _ready(f, db, hr)
    f.api("POST", "/onboarding/submit", who, 200, json={"ids": [done]})
    out = f.api("POST", "/onboarding/bulk-edit", who, 200, json={"ids": [*ids, done], "department_id": hr["dept"], "designation_id": hr["desig"]}).json()
    assert out["changed"] == 3 and [s["id"] for s in out["skipped"]] == [done]      # a record under approval is not changed behind the approver
    recs = [f.api("GET", f"/onboarding/records/{i}", who, 200).json() for i in ids]
    assert all((r["department_id"], r["designation_id"], r["problems"]) == (hr["dept"], hr["desig"], []) for r in recs)
    f.api("POST", "/onboarding/bulk-edit", who, 422, json={"ids": ids})
    f.api("POST", "/onboarding/bulk-edit", f.user("plain@test.local"), 403, json={"ids": ids, "department_id": hr["dept"]})
