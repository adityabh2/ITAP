"""Time one large campaign with strict unique papers, on an empty throwaway database.

    DATABASE_URL=... SECRET_KEY=test-secret python -m scripts.qa.measure_campaign --kind recruitment --people 1000
    DATABASE_URL=... SECRET_KEY=test-secret python -m scripts.qa.measure_campaign --kind internal --people 500

Refuses a database that already has users. The question bank is written directly (each question distinct), everything
else goes through the API and, for work done in the background, through the worker's own job."""
import argparse
import logging
import os
import time

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import func, select

os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())

from app.core.security import create_access_token  # noqa: E402
from app.database.base import Base
from app.database.connection import engine
from app.database.session import SessionLocal
from app.main import app
from app.models import (Department, DepartmentCompetency, Designation, EmployeeProfile, Organization, Question, QuestionAllocation,
                        QuestionOption, Role, Skill, User, UserRole)
from app.modules.question_allocation.identity import fingerprint
from app.services.bootstrap import bootstrap

SKILLS = ("Linux", "Docker", "Kubernetes", "AWS", "Terraform", "Ansible", "Networking", "Python")
DIFFICULTY = ("easy", "medium", "medium", "medium", "hard")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--kind", choices=("recruitment", "internal"), required=True)
    p.add_argument("--people", type=int, default=500)
    p.add_argument("--questions", type=int, default=20)
    a = p.parse_args()
    logging.disable(logging.INFO)
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if db.scalar(select(func.count()).select_from(User)):
        raise SystemExit("This database already has users. Use an empty one.")
    bootstrap(db)
    org = db.scalar(select(Organization))
    roles = dict(db.execute(select(Role.code, Role.id)).all())
    admin = User(organization_id=org.id, email="volume@test.local", full_name="Volume Test", status="active", email_verified=True)
    skills = [Skill(name=s) for s in SKILLS]
    db.add_all([admin, *skills])
    db.flush()
    db.add_all([EmployeeProfile(user_id=admin.id), UserRole(user_id=admin.id, role_id=roles["super_admin"])])
    used = skills[:4] if a.kind == "recruitment" else skills
    each = int(a.people * a.questions / len(used) * 2) + 50
    rows = []
    for s in used:
        for i in range(each):
            title = f"{s.name} q{i} a{i * 7}x b{i * 13}y c{i * 29}z d{i * 31}w"
            rows.append(Question(qtype="single", title=title, skill_id=s.id, difficulty=DIFFICULTY[i % 5], marks=1, status="active",
                                 fingerprint=fingerprint(title, [f"right {s.name}{i}", f"wrong {s.name}{i}"]), created_by=admin.id))
    db.add_all(rows)
    db.flush()
    db.add_all(QuestionOption(question_id=q.id, text=f"{word} {q.title}", is_correct=word == "right", position=i)
               for q in rows for i, word in enumerate(("right", "wrong")))
    departments = [Department(organization_id=org.id, name=f"Department {i}") for i in range(4)]
    db.add_all(departments)
    db.flush()
    if a.kind == "internal":
        titles = {}
        for i, d in enumerate(departments):
            db.add_all(DepartmentCompetency(department_id=d.id, skill_id=s.id, required_level=3) for s in skills[i * 2:i * 2 + 2])
            titles[d.id] = Designation(organization_id=org.id, name=f"Engineer {i}")
        db.add_all(titles.values())
        db.flush()
        for i in range(a.people):
            u = User(organization_id=org.id, email=f"e{i}@test.local", full_name=f"Employee {i}", status="active", email_verified=True)
            db.add(u)
            db.flush()
            d = departments[i % 4].id
            db.add_all([EmployeeProfile(user_id=u.id, department_id=d, designation_id=titles[d].id), UserRole(user_id=u.id, role_id=roles["employee"])])
    db.commit()
    print(f"{engine.dialect.name}: {a.kind}, {a.people} people, {a.questions} questions each, bank of {len(rows)}", flush=True)
    head = {"Authorization": f"Bearer {create_access_token(admin)}"}
    with TestClient(app) as c:
        def call(label, method, path, **kw):
            t = time.perf_counter()
            r = c.request(method, "/api" + path, headers=head, **kw)
            print(f"  {label:34} {time.perf_counter() - t:7.1f} s  {r.status_code}", flush=True)
            if r.status_code not in (200, 201, 202):
                raise SystemExit(r.text[:500])
            return r.json()

        if a.kind == "recruitment":
            job = call("create a job", "POST", "/recruitment/jobs", json={"title": "Volume", "skills": [{"skill_id": s.id} for s in used]})
            for i in range(0, a.people, 500):
                call("import candidates", "POST", f"/recruitment/jobs/{job['id']}/candidates", json={"candidates": [
                    {"full_name": f"Person {n}", "email": f"p{n}@example.org"} for n in range(i, min(i + 500, a.people))]})
            body = {"name": "Volume", "question_count": a.questions, "duration_minutes": 30, "window_hours": 24, "mode": "normal", "unique_papers": True}
            out = call("create the campaign", "POST", f"/recruitment/jobs/{job['id']}/assessment", json=body)
        else:
            body = {"template": "itap_standard", "name": "Volume", "question_count": a.questions, "all_employees": True,
                    "personal_topics": True, "unique_papers": True, "publish_mode": "now", "mode": "normal"}
            call("who sits it", "POST", "/assessments/audience-preview", json={"targets": {"all_employees": True}})
            out = call("create the campaign", "POST", "/assessments/quick-create", json=body)
        if out.get("campaign_id"):
            from app.modules.campaigns import service as campaigns
            t = time.perf_counter()
            while campaigns.run_due(db):
                db.expire_all()
            print(f"  {'finished by the worker':34} {time.perf_counter() - t:7.1f} s", flush=True)
            out = call("campaign progress", "GET", f"/campaigns/{out['campaign_id']}")
    db.expire_all()
    given = list(db.execute(select(QuestionAllocation.user_id, QuestionAllocation.question_id)))
    assert len(given) == a.people * a.questions, f"{len(given)} questions given out"
    assert len({q for _, q in given}) == len(given), "a question was given to two people"
    print(f"  checked: {len({u for u, _ in given})} papers, no question given twice")
    db.close()


if __name__ == "__main__":
    main()
