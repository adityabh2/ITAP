"""An employee enrolling through the public pages, for the tests."""
from sqlalchemy import select

from app.core.crypto import decrypt_str
from app.models import EmailNotificationJob, EmailProviderSettings


def mail_on(db):
    db.add(EmailProviderSettings(host="smtp.test.local", port=587, sender_email="no@test.local", is_enabled=True))
    db.commit()


def emailed_code(db, email):
    db.expire_all()
    job = db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.template_code == "enrollment_code", EmailNotificationJob.to_email == email)
                    .order_by(EmailNotificationJob.id.desc()).limit(1))
    return decrypt_str(job.context["code_enc"])


def post(client, step, expect=200, **body):
    r = client.post(f"/api/auth/enroll/{step}", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def enroll(client, db, email="nora@test.local", code="EMP-7", exception=False, expect=201, **profile):
    """The whole way: code and e-mail, the six digits when mail is on, the profile."""
    s = post(client, "start", employee_code=code, email=email, exception=exception)
    if s["state"] == "waiting":
        return s
    if s["state"] == "verify":
        post(client, "verify", ticket=s["ticket"], code=emailed_code(db, s["email"]))
    return post(client, "finish", expect, ticket=s["ticket"], **{"full_name": "Nora New", "topics": ["Linux"], **profile})
