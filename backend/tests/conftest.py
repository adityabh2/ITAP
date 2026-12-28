"""Tests run against TEST_DATABASE_URL (PostgreSQL in Docker) when set, else an in-memory SQLite DB."""
import os
import tempfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

os.environ.setdefault("EVIDENCE_DIR", tempfile.mkdtemp(prefix="itap-evidence-"))
os.environ.setdefault("SECRET_KEY", "test-secret")
# New installations must set ENCRYPTION_KEY (core.crypto.startup_check); tests use a fixed throwaway key.
os.environ.setdefault("ENCRYPTION_KEY", "kU6YJ8gL0m3bUu0jY2y1o7jvC0Qxk9vH3nV5c8bWq2E=")
os.environ["SEED_ADMIN_PASSWORD"] = ""  # tests create their own users

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core import clock  # noqa: E402
from app.core.rate_limit import auth_limiter  # noqa: E402
from app.database import session as db_module  # noqa: E402
from app.integrations.ai import saved_key  # noqa: E402
from app.database.base import Base, TimestampMixin  # noqa: E402
from app.database.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import EmployeeProfile, Organization, Role, User, UserRole  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.services.bootstrap import bootstrap  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
PASSWORD = "Str0ngPassw0rd"


def ist(y, mo, d, h, mi=0, s=0, us=0) -> datetime:
    return datetime(y, mo, d, h, mi, s, us, tzinfo=IST).astimezone(timezone.utc)


@event.listens_for(TimestampMixin, "before_insert", propagate=True)
def _created_at_follows_the_simulated_clock(mapper, connection, row):
    """created_at normally comes from the database's own clock. When a test simulates a date, new rows get that date
    too; otherwise a test about "older than three days" starts failing once the real date passes the simulated one."""
    if clock._override is not None and row.created_at is None:
        row.created_at = clock._override


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """The auth rate limiter is per process; every test starts with empty counters."""
    auth_limiter.reset()
    saved_key.forget()
    yield
    auth_limiter.reset()


_built: list[str] = []


def _empty(eng) -> None:
    """Every table empty and every counter back at 1, as if the tables had just been created."""
    with eng.begin() as c:
        c.exec_driver_sql("""DO $$ DECLARE r record; BEGIN
            SET LOCAL session_replication_role = replica;
            FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP EXECUTE format('DELETE FROM %%I', r.tablename); END LOOP;
            FOR r IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' AND last_value IS NOT NULL LOOP
                EXECUTE format('ALTER SEQUENCE %%I RESTART', r.sequencename); END LOOP; END $$""")


@pytest.fixture()
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        eng = create_engine(url)
        if not _built:  # building the tables is slow on a real server: once per run, then emptied for every test
            Base.metadata.drop_all(eng)
            Base.metadata.create_all(eng)
            _built.append(url)
        else:
            _empty(eng)
    else:
        eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def Session(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db(Session):
    s = Session()
    bootstrap(s)
    yield s
    s.close()
    clock.set_now(None)


@pytest.fixture()
def client(Session, db, monkeypatch):
    def _get_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()
    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(db_module, "SessionLocal", Session)
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


class Factory:
    def __init__(self, db, client):
        self.db, self.client = db, client

    def user(self, email, name=None, roles=("employee",), department_id=None, designation_id=None, manager_id=None):
        org = self.db.scalar(select(Organization))
        u = User(organization_id=org.id, email=email, full_name=name or email.split("@")[0].title(),
                 password_hash=hash_password(PASSWORD), status="active", email_verified=True)
        self.db.add(u)
        self.db.flush()
        self.db.add(EmployeeProfile(user_id=u.id, department_id=department_id, designation_id=designation_id,
                                    manager_id=manager_id))
        for code in set(roles) | {"employee"}:
            self.db.add(UserRole(user_id=u.id, role_id=self.db.scalar(select(Role.id).where(Role.code == code))))
        self.db.commit()
        return u

    def headers(self, user):
        return {"Authorization": f"Bearer {create_access_token(user)}"}

    def api(self, method, path, user, expect=None, **kw):
        r = self.client.request(method, "/api" + path, headers={**self.headers(user), **kw.pop("headers", {})}, **kw)
        if expect is not None:
            assert r.status_code == expect, f"{method} {path} -> {r.status_code}: {r.text}"
        return r

    def question(self, admin, title, options, correct, qtype="single", marks=1, negative=0, skill_id=None, category_id=None,
                 difficulty="medium"):
        body = {"qtype": qtype, "title": title, "marks": marks, "negative_marks": negative, "skill_id": skill_id,
                "category_id": category_id, "difficulty": difficulty,
                "scenario": "Scenario text" if qtype in ("scenario", "situation") else None,
                "options": [{"text": o, "is_correct": i in correct} for i, o in enumerate(options)]}
        return self.api("POST", "/questions", admin, 201, json=body).json()

    def assessment(self, admin, question_ids, user_ids, mode="normal", **settings):
        s = {"duration_minutes": 15, "question_ids": question_ids, "shuffle_questions": False, "shuffle_options": False,
             "negative_marking": True, "reminders_minutes": [], **settings}
        a = self.api("POST", "/assessments", admin, 201, json={"name": "Weekly check", "mode": mode, "settings": s,
                                                                "targets": {"user_ids": user_ids}}).json()
        self.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
        return a

    def schedule_once(self, admin, assessment_id, opens_local: str, window_minutes: int):
        self.api("POST", f"/assessments/{assessment_id}/schedules", admin, 201,
                     json={"frequency": "once", "rule": {"once_at": opens_local, "window_minutes": window_minutes},
                           "timezone": "Asia/Kolkata"}).json()
        insts = self.api("GET", f"/instances?assessment_id={assessment_id}", admin, 200).json()
        return insts[-1]


@pytest.fixture()
def f(db, client):
    return Factory(db, client)


@pytest.fixture()
def admin(f):
    return f.user("admin@test.local", "Admin", roles=("super_admin",))


def legacy_proposal(db, owner, name, topics, **kw) -> dict:
    """A module an employee proposed before modules became administrator-only (TALVO): such rows still exist and
    still wait for a manager, but can no longer be created through the API."""
    from app.models import EmployeeProfile, WorkModule
    from app.modules.learning_modules.service import module_out
    dept = db.scalar(select(EmployeeProfile.department_id).where(EmployeeProfile.user_id == owner.id))
    m = WorkModule(user_id=owner.id, department_id=dept, name=name, topics=list(topics), status="pending",
                   created_by=owner.id, **kw)
    db.add(m)
    db.commit()
    return module_out(db, m)
