"""The audit log's append-only rule lives in a PostgreSQL trigger, so these tests need a real PostgreSQL.

They run only when TEST_POSTGRES_URL points at an empty, throwaway database (CI provides one). Found in production:
deleting a person failed with "Internal server error" because wiping the name and e-mail out of that person's audit
rows is an UPDATE, which the trigger rejected. SQLite, used by the rest of the suite, has no such trigger.
"""
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_POSTGRES_URL is not set")


@pytest.fixture(scope="module")
def engine():
    from alembic import command
    from alembic.config import Config

    from app.core.config import settings
    old = settings.database_url
    settings.database_url = URL
    try:
        cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
        cfg.set_main_option("sqlalchemy.url", URL)
        command.upgrade(cfg, "head")
    finally:
        settings.database_url = old
    eng = create_engine(URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def pg(engine):
    with Session(engine) as s:
        yield s
        s.rollback()


def test_the_migrations_build_exactly_what_the_models_declare(engine):
    """Installations are built by the migrations and most tests by the models, so the two must not drift apart."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app import models  # noqa: F401 - registers every table
    from app.database.base import Base
    with engine.connect() as c:
        assert compare_metadata(MigrationContext.configure(c), Base.metadata) == []


def _audit_row(s) -> int:
    return s.execute(text(
        "INSERT INTO audit_logs (action, entity_type, entity_id, old_values, new_values, at) "
        "VALUES ('employee.create', 'user', '7', NULL, CAST(:v AS json), now()) RETURNING id"),
        {"v": '{"full_name": "Gina Gone", "email": "gone@test.local"}'}).scalar_one()


def test_audit_rows_still_cannot_be_changed_or_removed(pg):
    rid = _audit_row(pg)
    pg.commit()
    for sql in ("UPDATE audit_logs SET new_values = NULL WHERE id = :i", "UPDATE audit_logs SET action = 'x' WHERE id = :i",
                "DELETE FROM audit_logs WHERE id = :i"):
        with pytest.raises(DBAPIError, match="append-only"):
            pg.execute(text(sql), {"i": rid})
        pg.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        pg.execute(text("TRUNCATE audit_logs"))
    pg.rollback()


def test_a_scrub_may_change_only_the_recorded_values(pg):
    from app.modules.employees.deletion import audit_scrub
    rid = _audit_row(pg)
    pg.commit()
    with audit_scrub(pg):
        pg.execute(text("UPDATE audit_logs SET new_values = CAST(:v AS json) WHERE id = :i"),
                   {"i": rid, "v": '{"full_name": "[removed]"}'})
    pg.commit()
    assert "Gina" not in str(pg.execute(text("SELECT new_values FROM audit_logs WHERE id = :i"), {"i": rid}).scalar_one())
    # after the scrub block the rule is back in force, in the same transaction too
    with audit_scrub(pg):
        pass
    with pytest.raises(DBAPIError, match="append-only"):
        pg.execute(text("UPDATE audit_logs SET new_values = NULL WHERE id = :i"), {"i": rid})
    pg.rollback()
    # and even during a scrub nothing but the recorded values may change, and nothing may be deleted
    for sql in ("UPDATE audit_logs SET action = 'x' WHERE id = :i", "UPDATE audit_logs SET entity_id = '9' WHERE id = :i",
                "DELETE FROM audit_logs WHERE id = :i"):
        with pytest.raises(DBAPIError, match="append-only"):
            with audit_scrub(pg):
                pg.execute(text(sql), {"i": rid})
        pg.rollback()


def test_deleting_a_person_works_on_postgresql(pg):
    """The production failure itself: delete a person who has audit rows carrying their name and e-mail."""
    from types import SimpleNamespace

    from sqlalchemy import select

    from app.models import AuditLog, Organization, User
    from app.modules.employees.deletion import delete_employee
    from app.services.audit import audit
    from app.services.bootstrap import bootstrap
    import uuid
    tag = uuid.uuid4().hex[:8]  # the database is shared by the module: keep re-runs independent
    bootstrap(pg)
    org = pg.scalar(select(Organization))
    admin = User(organization_id=org.id, email=f"boss-{tag}@pg.test", full_name="Boss", status="active")
    emp = User(organization_id=org.id, email=f"gone-{tag}@pg.test", full_name="Gina Gone", status="active")
    pg.add_all([admin, emp])
    pg.flush()
    audit(pg, admin.id, "employee.create", "user", emp.id, new={"full_name": "Gina Gone", "email": f"gone-{tag}@pg.test"})
    pg.commit()
    out = delete_employee(pg, SimpleNamespace(id=admin.id), emp.id, "gina gone", None)
    assert out["status"] == "deleted"
    pg.expire_all()
    assert pg.get(User, emp.id).status == "deleted"
    rows = list(pg.scalars(select(AuditLog).where(AuditLog.entity_type == "user", AuditLog.entity_id == str(emp.id))))
    assert {r.action for r in rows} == {"employee.create", "employee.delete"}
    assert all("Gina" not in f"{r.old_values} {r.new_values}" and "@pg.test" not in f"{r.old_values} {r.new_values}" for r in rows)


def test_expertise_tables_exist_after_the_migrations_and_keep_a_topic_unique(pg):
    """Migration 0021 on PostgreSQL: the topic tables are there and the same topic cannot be stored twice."""
    import uuid

    from sqlalchemy.exc import IntegrityError

    from app.models import ExpertiseTopic
    key = f"topic-{uuid.uuid4().hex[:8]}"
    pg.add(ExpertiseTopic(name=key.upper(), key=key))
    pg.flush()
    assert pg.execute(text("SELECT suggested FROM expertise_topics WHERE key = :k"), {"k": key}).scalar_one() is False
    for table in ("user_topics", "department_topics"):
        assert pg.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() >= 0
    pg.add(ExpertiseTopic(name=key, key=key))
    with pytest.raises(IntegrityError):
        pg.flush()
