"""Measure one recruitment assessment for many candidates, on an empty throwaway database.

    DATABASE_URL=... SECRET_KEY=test-secret python -m scripts.qa.measure_volume --candidates 500 --workers 1

Refuses a database that already has users. On SQLite use one worker: it allows one writer at a time, so it shows the
time of each request and never the behaviour of many people at once. For that, use PostgreSQL and more workers.
Requests run in this process (no network, no nginx), so real users see more than these figures."""
import argparse
import logging
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import func, select

os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())  # the application will not start without one

from app.core import clock  # noqa: E402
from app.core.rate_limit import auth_limiter
from app.core.security import create_access_token
from app.database.base import Base
from app.database.connection import engine
from app.database.session import SessionLocal
from app.main import app
from app.models import EmployeeProfile, Organization, Role, Skill, User, UserRole
from app.modules.campaigns import service as campaigns
from app.services.bootstrap import bootstrap

SKILLS = ("Linux", "Docker", "Kubernetes", "AWS")
WORDS = ("mount", "route", "volume", "kernel", "bucket", "policy", "socket", "daemon", "subnet", "replica", "secret", "cluster", "image", "volume2", "token", "quota")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--candidates", type=int, default=500)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--sitters", type=int, default=150, help="how many of them take the examination")
    a = p.parse_args()
    logging.disable(logging.INFO)
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if db.scalar(select(func.count()).select_from(User)):
        raise SystemExit("This database already has users. Use an empty one.")
    bootstrap(db)
    org = db.scalar(select(Organization))
    admin = User(organization_id=org.id, email="volume@test.local", full_name="Volume Test", status="active", email_verified=True)
    skills = [Skill(name=s) for s in SKILLS]
    db.add_all([admin, *skills])
    db.flush()
    db.add(EmployeeProfile(user_id=admin.id))
    db.add(UserRole(user_id=admin.id, role_id=db.scalar(select(Role.id).where(Role.code == "super_admin"))))
    db.commit()
    head = {"Authorization": f"Bearer {create_access_token(admin)}"}
    ids = [s.id for s in skills]
    times: dict[str, list[float]] = {}

    with TestClient(app) as c:
        def call(label, method, path, headers=head, ok=(200, 201), **kw):
            t = time.perf_counter()
            r = c.request(method, "/api" + path, headers=headers, **kw)
            times.setdefault(label, []).append(time.perf_counter() - t)
            if r.status_code not in ok:
                raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
            return r.json()

        for s, name in zip(ids, SKILLS):
            for i in range(16):
                call("save a question", "POST", "/questions", json={
                    "qtype": "single", "title": f"{name} {WORDS[i]} {name}{i} topic{i * 7} case{i * 13}", "skill_id": s, "difficulty": "medium", "marks": 1,
                    "options": [{"text": f"right {i}", "is_correct": True}, {"text": f"wrong {i}", "is_correct": False}]})
        job = call("create a job", "POST", "/recruitment/jobs", json={"title": "Volume", "skills": [{"skill_id": s} for s in ids]})
        people = [{"full_name": f"Person {i}", "email": f"p{i}@example.org"} for i in range(a.candidates)]
        for i in range(0, len(people), 500):
            call("import candidates (whole file)", "POST", f"/recruitment/jobs/{job['id']}/candidates", json={"candidates": people[i:i + 500]})
        out = call(f"create and publish for {a.candidates}", "POST", f"/recruitment/jobs/{job['id']}/assessment",
                   json={"name": "Volume", "question_count": 20, "duration_minutes": 30, "window_hours": 24, "mode": "normal",
                         "unique_papers": False})  # 64 questions for everyone; measure_campaign times papers without repeats
        if out.get("status") == "queued":  # a large one is carried out by the worker: do its job here
            t = time.perf_counter()
            while campaigns.run_due(db):
                db.expire_all()
            times["finished by the worker"] = [time.perf_counter() - t]
            cid = out["campaign_id"]
            out = {**out, **call("campaign progress", "GET", f"/campaigns/{cid}"), **call("sign-in details", "POST", f"/campaigns/{cid}/credentials")}
            assert out["status"] == "done", out
        assert out["candidates"] == a.candidates == len({x["username"] for x in out["credentials"]})
        iid = out["instance_id"]
        clock.set_now(clock.now() + timedelta(minutes=2))  # it opens a minute after it is created

        def sit(cred):
            auth_limiter.reset()
            tok = call("candidate signs in", "POST", "/auth/candidate-login", headers={}, json={"username": cred["username"], "password": cred["password"]})
            h = {"Authorization": f"Bearer {tok['access_token']}"}
            ex = call("start", "POST", f"/exams/{iid}/start", headers=h)
            h["X-Exam-Session"] = ex["session_token"]
            qs = ex["questions"]
            assert len(qs) == len({q["id"] for q in qs}) == 20
            for q in qs[:10]:
                call("save an answer", "PUT", f"/attempts/{ex['attempt']['id']}/answers", headers=h,
                     json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][0]["id"]]})
            call("submit", "POST", f"/attempts/{ex['attempt']['id']}/submit", headers=h)

        t = time.perf_counter()
        with ThreadPoolExecutor(a.workers) as pool:
            list(pool.map(sit, out["credentials"][:a.sitters]))
        took = time.perf_counter() - t
        for _ in range(10):
            call("candidates page (25)", "GET", "/recruitment/applications?page=1&page_size=25")
            call("recruitment home", "GET", "/recruitment/dashboard")
            call("exams list", "GET", "/recruitment/assessments")
            call("compare candidates (all)", "GET", f"/recruitment/jobs/{job['id']}/results")
            call("monitoring page (25)", "GET", f"/instances/{iid}/assignments?page=1&page_size=25")
            call("monitoring header", "GET", f"/instances/{iid}")
        done = call("results", "GET", f"/recruitment/jobs/{job['id']}/results")["candidates"]
        assert sum(1 for r in done if r["percentage"] is not None) == a.sitters
    db.close()
    print(f"{engine.dialect.name}, {a.candidates} candidates, {a.sitters} sat it with {a.workers} at a time in {took:.1f}s")
    for k, v in times.items():
        v = sorted(v)
        print(f"  {k:38} n={len(v):5}  median {statistics.median(v) * 1000:8.0f} ms   95% {v[min(len(v) - 1, int(len(v) * .95))] * 1000:8.0f} ms")


if __name__ == "__main__":
    main()
