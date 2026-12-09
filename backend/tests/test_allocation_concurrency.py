"""Zero-overlap allocation under concurrency: two allocators racing on the same session must never produce
overlapping papers. The loser gets a 409 (retry) and the database keeps exactly one disjoint set of papers."""
import os
import threading

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core import clock
from app.models import AssessmentInstance, QuestionAllocation, Skill
from app.modules.question_allocation import service as allocation

from .conftest import ist


@pytest.fixture()
def unique_inst(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    sk = Skill(name="Networking")
    db.add(sk)
    db.commit()
    for i in range(12):
        f.question(admin, f"net question {i} uniq{i} word{i}", ["A", "B", "C"], [0], skill_id=sk.id)
    users = [f.user(f"c{i}@test.local", f"Conc {i}") for i in range(3)]
    s = {"duration_minutes": 15, "paper_mode": "unique", "reminders_minutes": [],
         "blueprint": [{"skill_id": sk.id, "difficulty": "medium", "count": 3}]}
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Race", "settings": s,
                                                         "targets": {"user_ids": [u.id for u in users]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    # Start from no papers so both allocators see the same empty state.
    f.api("DELETE", f"/instances/{inst['id']}/allocation", admin, 200)
    return inst, users


def _check_disjoint(db, iid, users):
    db.expire_all()
    rows = list(db.scalars(select(QuestionAllocation).where(QuestionAllocation.instance_id == iid,
                                                            QuestionAllocation.status == "reserved")))
    qids = [r.question_id for r in rows]
    assert len(qids) == len(set(qids)) == 3 * len(users)
    assert {r.user_id for r in rows} == {u.id for u in users}
    by_user = {}
    for r in rows:
        by_user.setdefault(r.user_id, set()).add(r.question_id)
    sets = list(by_user.values())
    assert all(not (a & b) for i, a in enumerate(sets) for b in sets[i + 1:])  # Q(A) ∩ Q(B) = ∅


def test_interleaved_allocators_never_overlap(f, admin, db, Session, unique_inst, monkeypatch):
    """Allocator A reads the eligible pool, then allocator B allocates and commits before A writes. A's stale
    choice collides with B's rows on the (instance_id, question_id) unique constraint and is refused."""
    inst, users = unique_inst
    real_eligible = allocation._eligible
    raced = {"done": False, "calls": 0, "blocked": False}
    postgres = db.bind.dialect.name == "postgresql"

    def racing_eligible(sess, settings, instance_id, lookback=True):
        pool = real_eligible(sess, settings, instance_id, lookback)
        if sess is db:
            raced["calls"] += 1
        # 1st call: A's capacity check (passes). 2nd call: the pool A draws its papers from. B tries to allocate
        # right after A has read it.
        if not raced["done"] and sess is db and raced["calls"] == 2:
            raced["done"] = True
            other = Session()
            try:
                if postgres:
                    # A holds SELECT ... FOR UPDATE on the session row, so B cannot even start: it must wait for A
                    # (here: give up after a short lock timeout, as B runs in A's thread and would wait forever).
                    from sqlalchemy import text
                    from sqlalchemy.exc import OperationalError
                    other.execute(text("SET lock_timeout = '1500ms'"))
                    try:
                        allocation.allocate(other, other.get(AssessmentInstance, inst["id"]), admin.id)
                        other.commit()
                    except OperationalError as exc:
                        raced["blocked"] = "lock" in str(exc).lower()
                        other.rollback()
                else:
                    allocation.allocate(other, other.get(AssessmentInstance, inst["id"]), admin.id)
                    other.commit()
            finally:
                other.close()
        return pool

    monkeypatch.setattr(allocation, "_eligible", racing_eligible)
    monkeypatch.setattr(allocation, "_rng", __import__("random").Random(1))  # same picks for both allocators
    row = db.get(AssessmentInstance, inst["id"])
    if postgres:
        # Row locking serialises the allocators: B was refused while A held the lock, and A then completes.
        allocation.allocate(db, row, admin.id)
        db.commit()
        assert raced["done"] and raced["blocked"]
    else:
        # SQLite has no row locks: B commits first and A's stale choice hits the unique constraint.
        with pytest.raises(HTTPException) as e:
            allocation.allocate(db, row, admin.id)
            db.commit()
        assert e.value.status_code == 409 and "concurrently" in str(e.value.detail)
        db.rollback()
        assert raced["done"]
    _check_disjoint(db, inst["id"], users)
    # A retry is idempotent: nothing is missing, nothing changes.
    monkeypatch.setattr(allocation, "_eligible", real_eligible)
    allocation.allocate(db, db.get(AssessmentInstance, inst["id"]), admin.id)
    db.commit()
    _check_disjoint(db, inst["id"], users)


def test_repeated_allocate_endpoint_is_idempotent(f, admin, db, unique_inst):
    inst, users = unique_inst
    for _ in range(3):
        f.api("POST", f"/instances/{inst['id']}/allocation", admin, 200)
    _check_disjoint(db, inst["id"], users)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(QuestionAllocation).where(
        QuestionAllocation.instance_id == inst["id"])) == 9
    # Paged allocation records: verification still covers the whole session.
    rep = f.api("GET", f"/instances/{inst['id']}/allocation?page=2&page_size=2", admin, 200).json()
    assert rep["papers_page"] == {"total": 3, "page": 2, "page_size": 2, "total_pages": 2}
    assert [p["name"] for p in rep["papers"]] == ["Conc 2"] and rep["verification"]["ok"]
    assert f.api("GET", f"/instances/{inst['id']}/allocation?page=1&q=conc 1", admin, 200).json()["papers_page"]["total"] == 1


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
                    reason="true parallel row locking needs PostgreSQL (SELECT ... FOR UPDATE)")
def test_parallel_threads_on_postgres(f, admin, db, Session, unique_inst):
    inst, users = unique_inst
    outcomes: list = []

    def run():
        s = Session()
        try:
            allocation.allocate(s, s.get(AssessmentInstance, inst["id"]), admin.id)
            s.commit()
            outcomes.append("ok")
        except HTTPException as e:
            s.rollback()
            outcomes.append(e.status_code)
        finally:
            s.close()

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("ok") >= 1 and all(o in ("ok", 409) for o in outcomes)
    _check_disjoint(db, inst["id"], users)
