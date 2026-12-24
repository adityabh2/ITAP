"""Every candidate gets their own one-time sign-in for one examination.

They are e-mailed one by one, never logged and never stored readable once sent; the true delivery status is shown.
New credentials cancel the old ones and keep the same attempt. A candidate reaches the one examination the
credentials were issued for: nothing of another candidate, of another job, or of the rest of the application."""
import json
import re

import pytest
from sqlalchemy import select

from app.core import clock
from app.models import AuditLog, CandidateCredential, EmailNotificationJob, EmailProviderSettings, IdempotencyKey
from app.modules.notifications import service as mail

from .conftest import ist
from .test_recruitment_assessment import _apps, _assess, hiring  # noqa: F401


@pytest.fixture()
def smtp(db, monkeypatch):
    """A working mail server that keeps what it was asked to send. `sent.fail` makes it refuse."""
    db.add(EmailProviderSettings(host="smtp.test.local", port=587, sender_email="talvo@test.local", is_enabled=True))
    db.commit()

    class Box(list):
        fail = False
    box = Box()

    def send(cfg, to, subject, body):
        if box.fail:
            raise RuntimeError("mailbox server refused the connection")
        box.append((to, subject, body))
    monkeypatch.setattr(mail.smtp, "send", send)
    return box


def _from_mail(body):
    return re.search(r"E-mail: (\S+)", body).group(1), re.search(r"Temporary password: (\S+)", body).group(1)


def _login(f, username, password, expect=200):
    r = f.client.post("/api/auth/candidate-login", json={"email" if "@" in username else "username": username, "password": password})
    assert r.status_code == expect, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"} if expect == 200 else r.json()


def test_each_candidate_is_mailed_their_own_working_credentials(f, admin, db, hiring, smtp):  # noqa: F811
    out = _assess(f, hiring)
    assert "credentials" not in out                                      # they went by e-mail, not to the screen
    assert {a["access_status"] for a in _apps(f, hiring)} == {"queued"}
    mail.process_email_queue(db)
    assert len(smtp) == 3 and len({to for to, _, _ in smtp}) == 3
    seen = set()
    for to, subject, body in smtp:
        assert subject == "Your TALVO Recruitment Assessment Access"
        for part in ("DevOps Engineer", "DevOps Engineer screening", "20 minutes", "/candidate/login"):
            assert part in body, part
        username, password = _from_mail(body)
        assert username == to and len(password) >= 12 and "works ONCE" in body
        seen.add((username, password))
        home = f.client.get("/api/candidate/home", headers=_login(f, username, password)).json()
        assert home["email"] == to
    assert len({u for u, _ in seen}) == len({p for _, p in seen}) == 3
    assert {a["access_status"] for a in _apps(f, hiring)} == {"used"}


def test_passwords_are_never_kept_readable_or_logged(f, admin, db, hiring, smtp, caplog):  # noqa: F811
    _assess(f, hiring)
    jobs = db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.template_code == "candidate_access")).all()
    waiting = json.dumps([j.context for j in jobs])
    mail.process_email_queue(db)
    db.expire_all()
    passwords = [_from_mail(b)[1] for _, _, b in smtp]
    stored = json.dumps([j.context for j in db.scalars(select(EmailNotificationJob)).all()])
    rows = " ".join(str(c.password_hash) for c in db.scalars(select(CandidateCredential)).all())
    trail = json.dumps([[a.old_values, a.new_values] for a in db.scalars(select(AuditLog)).all()], default=str)
    for p in passwords:
        assert all(p not in where for where in (waiting, stored, rows, trail, caplog.text))
    assert "password_enc" in waiting and "password_enc" not in stored        # encrypted while waiting, gone once sent


def test_without_a_mail_server_the_recruiter_gets_the_credentials_once_to_pass_on(f, admin, db, hiring):  # noqa: F811
    out = _assess(f, hiring)
    assert len(out["credentials"]) == 3 and {a["access_status"] for a in _apps(f, hiring)} == {"not_set_up"}
    c = out["credentials"][0]
    _login(f, c["username"], c["password"])
    assert _login(f, c["username"], "wrong-Password-1", 401)["detail"] == "The e-mail address and the access details do not match"
    assert _login(f, "TV-CND-AAAAAAAA", c["password"], 401)["detail"] == "The e-mail address and the access details do not match"


def test_new_credentials_cancel_the_old_ones_and_keep_the_same_attempt(f, admin, db, hiring, smtp):  # noqa: F811
    out = _assess(f, hiring)
    mail.process_email_queue(db)
    app = next(a for a in _apps(f, hiring) if a["email"] == "asha@example.org")
    old = _from_mail(next(b for to, _, b in smtp if to == "asha@example.org"))
    clock.set_now(ist(2026, 12, 7, 10, 5))
    hdr = _login(f, *old)
    first = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=hdr).json()
    fresh = f.api("POST", f"/recruitment/applications/{app['id']}/credentials", hiring["recruiter"], 200).json()
    assert fresh["emailed"] and "password" not in fresh                       # it went to the candidate: nobody else sees it
    mail.process_email_queue(db)
    new = _from_mail([b for to, _, b in smtp if to == "asha@example.org"][-1])
    assert new != old and next(a for a in _apps(f, hiring) if a["id"] == app["id"])["access_status"] == "resent"
    _login(f, *old, 401)
    r = f.client.get("/api/candidate/home", headers=hdr)                      # the session opened with them ends too
    assert r.status_code == 401 and r.json()["code"] == "credentials_replaced"
    again = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=_login(f, *new)).json()
    assert again["attempt"]["id"] == first["attempt"]["id"] and again["attempt"]["deadline_at"] == first["attempt"]["deadline_at"]
    f.api("POST", f"/recruitment/applications/{app['id']}/credentials", f.user("hm@test.local", roles=("hiring_manager",)), 403)
    assert db.scalar(select(AuditLog).where(AuditLog.action == "recruitment.credentials.reissue")) is not None


def test_a_mail_that_fails_is_shown_as_retrying_then_failed(f, admin, db, hiring, smtp):  # noqa: F811
    _assess(f, hiring)
    smtp.fail = True
    mail.process_email_queue(db)
    assert {a["access_status"] for a in _apps(f, hiring)} == {"retrying"}
    for h in range(1, 8):
        clock.set_now(ist(2026, 12, 7, 10 + h, 0))
        mail.process_email_queue(db)
    assert {a["access_status"] for a in _apps(f, hiring)} == {"failed"}
    # The assessment itself is untouched, and the failed messages can be sent again together.
    smtp.fail = False
    iid = _apps(f, hiring)[0]["instance_id"]
    assert f.api("POST", f"/instances/{iid}/retry-emails", admin, 200).json() == {"retried": 3}
    mail.process_email_queue(db)
    assert len(smtp) == 3 and {a["access_status"] for a in _apps(f, hiring)} == {"sent"}


def test_access_ends_when_the_window_closes(f, admin, db, hiring):  # noqa: F811
    c, unused = _assess(f, hiring)["credentials"][:2]
    clock.set_now(ist(2026, 12, 8, 10, 0))
    hdr = _login(f, c["username"], c["password"])
    clock.set_now(ist(2026, 12, 8, 10, 25))                                  # closed 24 hours after opening at 10:01
    assert "closed" in _login(f, unused["username"], unused["password"], 403)["detail"]
    assert f.client.get("/api/candidate/home", headers=hdr).status_code == 401


def test_a_sign_in_opens_the_examination_once_and_the_session_survives_a_reload(f, admin, db, hiring):  # noqa: F811
    out = _assess(f, hiring)
    c = out["credentials"][0]
    clock.set_now(ist(2026, 12, 7, 10, 5))
    hdr = _login(f, c["email"], c["password"])
    attempt = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=hdr).json()["attempt"]["id"]
    assert _login(f, c["email"], c["password"], 403)["code"] == "used"          # a second browser gets nothing
    clock.set_now(ist(2026, 12, 7, 12, 30))                                     # a long pause, then the same browser again
    assert f.client.get("/api/candidate/home", headers=hdr).status_code == 200
    assert f.client.post(f"/api/exams/{out['instance_id']}/start", headers=hdr).status_code in (200, 409)
    app = next(a for a in _apps(f, hiring) if a["id"] == c["application_id"])
    assert app["access"]["status"] == "used" and app["access"]["used_at"] and app["access"]["expires_at"]
    assert attempt


def test_two_sign_ins_at_the_same_moment_cannot_both_win(f, admin, db, hiring, monkeypatch):  # noqa: F811
    from app.modules.recruitment import credentials
    c = _assess(f, hiring)["credentials"][0]
    clock.set_now(ist(2026, 12, 7, 10, 5))
    real, seen = credentials._find, []

    def slow(s, name, password):  # the second one arrives after the first has read "not used yet"
        found = real(s, name, password)
        if not seen:
            seen.append(1)
            seen.append(f.client.post("/api/auth/candidate-login", json={"email": c["email"], "password": c["password"]}).status_code)
        return found
    monkeypatch.setattr(credentials, "_find", slow)
    codes = [f.client.post("/api/auth/candidate-login", json={"email": c["email"], "password": c["password"]}).status_code, seen[1]]
    assert sorted(codes) == [200, 403]


def test_a_sign_in_before_the_opening_is_not_wasted(f, admin, db, hiring):  # noqa: F811
    c = _assess(f, hiring, opens_at="2026-12-07T14:00")["credentials"][0]
    r = _login(f, c["email"], c["password"], 403)
    assert r["code"] == "not_open" and "14:00" in r["detail"] and "not been used" in r["detail"]
    assert _login(f, c["email"], "wrong-Password-1", 401)["code"] == "bad_credentials"   # the time is told only to the right person
    clock.set_now(ist(2026, 12, 7, 13, 40))
    _login(f, c["email"], c["password"])


def test_hr_chooses_the_kind_and_how_long_it_works(f, admin, db, hiring):  # noqa: F811
    f.api("PUT", "/recruitment/access-policy", hiring["recruiter"], 200, json={"method": "code", "valid_hours": 2})
    f.api("PUT", "/recruitment/access-policy", hiring["recruiter"], 422, json={"method": "none"})
    f.api("PUT", "/recruitment/access-policy", f.user("hm@test.local", roles=("hiring_manager",)), 403, json={"method": "link"})
    c, late = _assess(f, hiring)["credentials"][:2]
    assert re.fullmatch(r"[2-9A-HJ-NP-Z]{5}-[2-9A-HJ-NP-Z]{5}", c["password"])
    clock.set_now(ist(2026, 12, 7, 10, 5))
    _login(f, c["email"], c["password"].lower().replace("-", " "))
    clock.set_now(ist(2026, 12, 7, 12, 30))
    assert _login(f, late["email"], late["password"], 403)["code"] == "expired"
    f.api("PUT", "/recruitment/access-policy", hiring["recruiter"], 200, json={"method": "link"})
    new = f.api("POST", f"/recruitment/applications/{late['application_id']}/credentials", hiring["recruiter"], 200).json()
    user, secret = new["login_url"].split("#")[1].split(".", 1)
    _login(f, user, secret)


def test_revoking_ends_the_sign_in_and_the_session(f, admin, db, hiring):  # noqa: F811
    c = _assess(f, hiring)["credentials"][0]
    clock.set_now(ist(2026, 12, 7, 10, 5))
    hdr = _login(f, c["email"], c["password"])
    f.api("POST", f"/recruitment/applications/{c['application_id']}/credentials/revoke", hiring["recruiter"], 200)
    assert f.client.get("/api/candidate/home", headers=hdr).status_code == 401
    _login(f, c["email"], c["password"], 401)
    f.api("POST", f"/recruitment/applications/{c['application_id']}/credentials/revoke", hiring["recruiter"], 409)
    f.api("POST", f"/recruitment/applications/{c['application_id']}/credentials/revoke", f.user("e@test.local"), 403)


def test_a_hired_candidate_becomes_one_onboarding_record_and_the_recruitment_history_stays(f, admin, db, hiring):  # noqa: F811
    from app.models import Candidate, OnboardingRecord, User
    c = _assess(f, hiring)["credentials"][0]
    url = f"/recruitment/applications/{c['application_id']}"
    hr = f.user("hr@test.local", roles=("hr_manager", "recruiter"))
    f.api("POST", url + "/employee", hr, 409, json={})                                  # not hired
    from app.models import CandidateApplication
    db.get(CandidateApplication, c["application_id"]).stage = "hired"
    db.commit()
    f.api("POST", url + "/employee", hiring["recruiter"], 403, json={})                 # a recruiter alone cannot make employees
    rid = f.api("POST", url + "/employee", hr, 201, json={"email": c["email"], "employee_code": "EMP-90"}).json()["onboarding_record_id"]
    f.api("POST", url + "/employee", hr, 409, json={})
    db.expire_all()
    rec, cand = db.get(OnboardingRecord, rid), db.scalar(select(Candidate).where(Candidate.email == c["email"]))
    assert (rec.status, rec.full_name, rec.department_id) == ("draft", c["candidate"], hiring["job"]["department_id"])
    account = db.get(User, cand.user_id)
    assert account.status == "candidate" and account.email != c["email"]                # history kept, address free for the employee account
    from app.modules.onboarding.service import problems
    assert not [p for p in problems(db, [rec])[rid] if p["kind"] == "duplicate"]
    assert f.api("GET", url, hr, 200).json()["employee_record"] == rid
    _login(f, c["username"], c["password"], 401)


def test_candidate_a_cannot_reach_candidate_b_or_their_own_other_examination(f, admin, db, hiring):  # noqa: F811
    out = _assess(f, hiring)
    by_mail = {c["email"]: c for c in out["credentials"]}
    clock.set_now(ist(2026, 12, 7, 10, 5))
    b = _login(f, by_mail["ben@example.org"]["username"], by_mail["ben@example.org"]["password"])
    b_attempt = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=b).json()["attempt"]["id"]
    # Asha also applies for a second job with its own examination.
    job2 = f.api("POST", "/recruitment/jobs", hiring["recruiter"], 201, json={"title": "Linux Admin", "skills": [{"skill_id": hiring["skills"]["Linux"].id}]}).json()
    f.api("POST", f"/recruitment/jobs/{job2['id']}/candidates", hiring["recruiter"], 200, json={"candidates": [{"full_name": "Asha Rao", "email": "asha@example.org"}]})
    second = f.api("POST", f"/recruitment/jobs/{job2['id']}/assessment", hiring["recruiter"], 201,
                   json={"name": "Linux only", "question_count": 2, "mode": "normal", "unique_papers": False}).json()
    a1 = _login(f, by_mail["asha@example.org"]["username"], by_mail["asha@example.org"]["password"])
    a2 = _login(f, second["credentials"][0]["username"], second["credentials"][0]["password"])
    for h, own, other in ((a1, out["instance_id"], second["instance_id"]), (a2, second["instance_id"], out["instance_id"])):
        assert [x["instance_id"] for x in f.client.get("/api/my/assessments", headers=h).json()["items"]] == [own]
        assert [x["instance_id"] for x in f.client.get("/api/candidate/home", headers=h).json()["applications"]] == [own]
        assert f.client.get(f"/api/exams/{own}/briefing", headers=h).status_code == 200
        assert f.client.get(f"/api/exams/{other}/briefing", headers=h).status_code == 403
        assert f.client.post(f"/api/exams/{other}/start", headers=h).status_code == 403
        for call in (("get", ""), ("post", "/submit"), ("post", "/resume"), ("get", "/review")):
            assert getattr(f.client, call[0])(f"/api/attempts/{b_attempt}{call[1]}", headers=h).status_code == 403, call
    for path in ("/api/employees?page=1", "/api/questions?page=1", "/api/recruitment/applications?page=1", "/api/reports/results",
                 "/api/instances", "/api/notifications", "/api/me/onboarding", "/api/dashboard/home"):
        assert f.client.get(path, headers=a1).status_code in (403, 404), path


def test_leaving_the_process_ends_access(f, admin, db, hiring):  # noqa: F811
    c = next(x for x in _assess(f, hiring)["credentials"] if x["email"] == "asha@example.org")
    app = next(a for a in _apps(f, hiring) if a["email"] == "asha@example.org")
    f.api("POST", f"/recruitment/applications/{app['id']}/stage", hiring["recruiter"], 200, json={"stage": "withdrawn", "note": "Took another job"})
    _login(f, c["username"], c["password"], 401)
    f.api("POST", f"/recruitment/applications/{app['id']}/credentials", hiring["recruiter"], 409)


def test_guessing_passwords_is_slowed_down(f, admin, db, hiring):  # noqa: F811
    c = _assess(f, hiring)["credentials"][0]
    codes = [f.client.post("/api/auth/candidate-login", json={"username": c["username"], "password": f"guess-{i}"}).status_code for i in range(14)]
    assert codes[0] == 401 and codes[-1] == 429


def test_recruitment_examinations_are_listed_with_progress_and_mail_status(f, admin, db, hiring, smtp):  # noqa: F811
    out = _assess(f, hiring)
    smtp.fail = True
    mail.process_email_queue(db)
    clock.set_now(ist(2026, 12, 7, 10, 5))   # it opens a minute after it is created
    row = f.api("GET", "/recruitment/assessments", hiring["recruiter"], 200).json()
    assert [(r["instance_id"], r["job"], r["name"], r["candidates"]) for r in row] == [
        (out["instance_id"], "DevOps Engineer", "DevOps Engineer screening", 3)]
    assert row[0]["progress"] == {"pending": 3} and row[0]["access"] == {"retrying": 3} and row[0]["state"] == "open"
    f.api("GET", "/recruitment/assessments", f.user("plain@test.local"), 403)
    # A hiring manager sees only the jobs they are responsible for.
    assert f.api("GET", "/recruitment/assessments", f.user("hm2@test.local", roles=("hiring_manager",)), 200).json() == []


def test_a_recruiter_cannot_resend_the_mails_of_an_employee_examination(f, admin, db, hiring):  # noqa: F811
    from app.models import AssessmentInstance
    iid = _assess(f, hiring)["instance_id"]
    f.api("POST", f"/instances/{iid}/retry-emails", hiring["recruiter"], 200)
    for a in _apps(f, hiring):   # the same session, no longer linked to any candidate
        from app.models import CandidateApplication
        db.get(CandidateApplication, a["id"]).instance_id = None
    db.commit()
    assert db.get(AssessmentInstance, iid) is not None
    f.api("POST", f"/instances/{iid}/retry-emails", hiring["recruiter"], 403)


def test_resending_touches_only_this_examinations_mails(f, admin, db, hiring):  # noqa: F811
    """Other messages carry other ids in the same place of their key (a monthly review with the same number)."""
    iid = _assess(f, hiring)["instance_id"]
    db.add(EmailNotificationJob(dedupe_key=f"email:cycle-open:{iid}:1", template_code="review_opened", to_email="x@test.local",
                                context={}, send_after=clock.now(), status="failed"))
    db.commit()
    assert f.api("POST", f"/instances/{iid}/retry-emails", admin, 200).json() == {"retried": 0}


def test_a_second_copy_of_the_request_makes_nothing_even_without_a_mail_server(f, admin, db, hiring, monkeypatch):  # noqa: F811
    """The answer holds passwords here, so it is not kept, but the request must still run only once."""
    from app.modules.recruitment import assessment
    real, inner = assessment._publish, []
    body = {"name": "Screening", "question_count": 4, "duration_minutes": 20, "window_hours": 48, "mode": "normal",
            "request_key": "click-1"}
    url = f"/recruitment/jobs/{hiring['job']['id']}/assessment"

    def publish(*a, **kw):  # the second copy arrives while the first is still being published
        if not inner:
            inner.append(None)
            inner[0] = f.api("POST", url, hiring["recruiter"], json=body)
        return real(*a, **kw)
    monkeypatch.setattr(assessment, "_publish", publish)
    first = f.api("POST", url, hiring["recruiter"], json=body)
    assert first.status_code in (200, 201), first.text
    assert inner[0].status_code == 409 and "already being created" in inner[0].text
    passwords = [c["password"] for c in first.json()["credentials"]]
    db.expire_all()
    stored = json.dumps([r.response for r in db.scalars(select(IdempotencyKey))])
    assert passwords and not any(p in stored for p in passwords)
    later = f.api("POST", url, hiring["recruiter"], json=body)
    assert later.status_code == 409 and "New sign-in details" in later.text
    assert len(f.api("GET", "/recruitment/assessments", hiring["recruiter"], 200).json()) == 1
