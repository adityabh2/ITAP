"""Question Bank bulk actions and export (plan 2026-12-08 admin UI, Tasks 1–2). "Delete" archives; nothing is ever
hard-deleted; a selection by filter is re-checked on the server; every change is audited."""
import csv
import io

from sqlalchemy import select

from app.models import AuditLog, Question, QuestionFlag, WorkModule


def _q(f, admin, title, **kw):
    return f.question(admin, title, ["right", "wrong"], [0], **kw)["id"]


def _set(db, qid, status):
    db.get(Question, qid).status = status
    db.commit()


def _bulk(f, user, body, expect=200):
    return f.api("POST", "/questions/bulk-action", user, expect, json=body).json()


def _status(db, qid):
    db.expire_all()
    return db.get(Question, qid).status


def test_bulk_approve_and_reject_only_drafts(f, admin, db):
    a, b, c = (_q(f, admin, f"Bulk draft {i}?") for i in range(3))
    _set(db, a, "draft")
    _set(db, b, "draft")
    out = _bulk(f, admin, {"action": "approve", "ids": [a, c]})
    assert out["done"] == 1 and out["total"] == 2 and _status(db, a) == "active"
    assert out["skipped"] == [{"id": c, "reason": "Already active"}]
    out = _bulk(f, admin, {"action": "reject", "ids": [b, c]})
    assert out["done"] == 1 and _status(db, b) == "rejected" and out["skipped"][0]["id"] == c


def test_bulk_archive_activate_deactivate(f, admin, db):
    a, b = _q(f, admin, "Archive me?"), _q(f, admin, "Block me?")
    assert _bulk(f, admin, {"action": "archive", "ids": [a, a]})["done"] == 1  # duplicates counted once
    assert _status(db, a) == "archived"
    assert _bulk(f, admin, {"action": "deactivate", "ids": [b]})["done"] == 1 and _status(db, b) == "blocked"
    out = _bulk(f, admin, {"action": "activate", "ids": [a, b]})
    assert out["done"] == 2 and _status(db, a) == "active" and _status(db, b) == "active"
    _set(db, b, "rejected")
    out = _bulk(f, admin, {"action": "archive", "ids": [b]})
    assert out["done"] == 0 and "rejected" in out["skipped"][0]["reason"].lower()
    assert db.get(Question, a) is not None  # never hard-deleted


def test_bulk_by_filter_rechecks_the_count(f, admin, db):
    ids = [_q(f, admin, f"Filter target {i}?", difficulty="hard") for i in range(3)]
    other = _q(f, admin, "Not in filter?", difficulty="easy")
    flt = {"difficulty": "hard", "status": "active"}
    _bulk(f, admin, {"action": "archive", "filter": flt, "expected_total": 2}, expect=409)
    assert all(_status(db, i) == "active" for i in ids)  # nothing touched on mismatch
    out = _bulk(f, admin, {"action": "archive", "filter": flt, "expected_total": 3})
    assert out["done"] == 3 and _status(db, other) == "active"


def test_bulk_assign_module_and_validation(f, admin, db):
    a = _q(f, admin, "Assign me?")
    m = WorkModule(user_id=admin.id, name="Refunds", status="active")
    db.add(m)
    db.commit()
    assert _bulk(f, admin, {"action": "assign_module", "ids": [a], "module_id": m.id})["done"] == 1
    db.expire_all()
    assert db.get(Question, a).module_id == m.id
    _bulk(f, admin, {"action": "assign_module", "ids": [a], "module_id": 999999}, expect=404)
    _bulk(f, admin, {"action": "explode", "ids": [a]}, expect=422)
    _bulk(f, admin, {"action": "archive"}, expect=422)                       # neither ids nor filter
    _bulk(f, admin, {"action": "archive", "filter": {}}, expect=422)          # filter needs expected_total


def test_bulk_cap(f, admin):
    _bulk(f, admin, {"action": "archive", "ids": list(range(1, 5002))}, expect=422)


def test_bulk_requires_questions_manage(f, admin, db):
    a = _q(f, admin, "Protected?")
    am = f.user("am@test.local", "Assess Manager", roles=("assessment_manager",))
    # assessment_manager has questions.manage in this product; an employee and a performance reviewer do not.
    pr = f.user("prq@test.local", "Perf Reviewer", roles=("performance_reviewer",))
    _bulk(f, pr, {"action": "archive", "ids": [a]}, expect=403)
    f.api("POST", "/questions/export", pr, 403, json={"ids": [a]})
    assert _bulk(f, am, {"action": "archive", "ids": [a]})["done"] == 1


def test_bulk_is_audited(f, admin, db):
    a = _q(f, admin, "Audit me?")
    _bulk(f, admin, {"action": "archive", "ids": [a]})
    row = db.scalar(select(AuditLog).where(AuditLog.action == "question.archive", AuditLog.entity_id == str(a)))
    assert row is not None and row.new_values.get("bulk") is True


def test_export_selected_and_filtered(f, admin, db):
    a = _q(f, admin, "Export one?", difficulty="hard")
    _q(f, admin, "Export two?", difficulty="easy")
    res = f.api("POST", "/questions/export", admin, 200, json={"ids": [a]})
    assert res.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(res.text.lstrip("﻿"))))
    assert len(rows) == 1 and rows[0]["question"] == "Export one?" and rows[0]["difficulty"] == "hard"
    assert rows[0]["correct"] == "right" and rows[0]["options"] == "right | wrong"
    res = f.api("POST", "/questions/export", admin, 200, json={"filter": {"q": "Export"}, "expected_total": 2})
    assert len(list(csv.DictReader(io.StringIO(res.text.lstrip("﻿"))))) == 2


def test_picked_ids_are_rechecked_against_the_filters(f, admin, db):
    """Final review #1: a picked row that has since left the filtered list is skipped, never acted on."""
    a, b = _q(f, admin, "Still active?"), _q(f, admin, "Archived since?")
    _set(db, b, "archived")
    out = _bulk(f, admin, {"action": "deactivate", "ids": [a, b], "filter": {"status": "active"}})
    assert out["done"] == 1 and out["skipped"] == [{"id": b, "reason": "No longer matches the filters"}]
    assert _status(db, b) == "archived"


def test_bulk_approve_resolves_flags_on_active_questions(f, admin, db):
    """Final review #3: approving a flagged (active) question resolves its open flags, like the single approve."""
    a = _q(f, admin, "Flagged?")
    db.add(QuestionFlag(question_id=a, user_id=admin.id, category="unclear", reason="Confusing"))
    db.commit()
    out = _bulk(f, admin, {"action": "approve", "ids": [a]})
    assert out["done"] == 1 and out["skipped"] == []
    db.expire_all()
    assert db.scalar(select(QuestionFlag).where(QuestionFlag.question_id == a)).status == "resolved"
    assert _bulk(f, admin, {"action": "approve", "ids": [a]})["skipped"][0]["reason"] == "Already active"


def test_bulk_rejects_malformed_bodies(f, admin):
    a = _q(f, admin, "Malformed?")
    for body in ({"action": "archive", "ids": ["x"]}, {"action": "archive", "ids": "1"},
                 {"action": "archive", "filter": "abc", "expected_total": 1},
                 {"action": "archive", "filter": {"category_id": "abc"}, "expected_total": 1},
                 {"action": "archive", "filter": {"q": ["a"]}, "expected_total": 1},
                 {"action": "archive", "filter": {}, "expected_total": "many"},
                 {"action": "assign_module", "ids": [a], "module_id": "x"}):
        _bulk(f, admin, body, expect=422)
    f.api("POST", "/questions/export", admin, 422, json={"ids": ["x"]})


def test_export_guards_tab_and_carriage_return(f, admin, db):
    a = _q(f, admin, "Tab title?")
    db.get(Question, a).title = "	=cmd"
    db.commit()
    res = f.api("POST", "/questions/export", admin, 200, json={"ids": [a]})
    row = next(csv.DictReader(io.StringIO(res.text.lstrip("﻿"))))
    assert row["question"].startswith("'")


def test_unticked_rows_stay_out_of_an_all_matching_action(f, admin, db):
    a, b, c = (_q(f, admin, f"Leave out {i}?") for i in ("one", "two", "three"))
    body = {"action": "archive", "filter": {"q": "Leave out"}, "expected_total": 3, "exclude_ids": [b]}
    assert _bulk(f, admin, body)["done"] == 2
    assert [_status(db, i) for i in (a, b, c)] == ["archived", "active", "archived"]
    _bulk(f, admin, {**body, "exclude_ids": "x"}, 422)


def test_bulk_and_single_actions_share_their_audit_names(f, admin, db):
    a = _q(f, admin, "Named the same?")
    for action in ("deactivate", "activate", "approve"):
        if action == "approve":
            _set(db, a, "draft")
        _bulk(f, admin, {"action": action, "ids": [a]})
    names = set(db.scalars(select(AuditLog.action).where(AuditLog.entity_type == "question", AuditLog.entity_id == str(a))))
    assert {"question.block", "question.restore", "question.quality_approve"} <= names


def test_bank_shows_the_module_and_sorts_by_module_status_and_difficulty(f, admin, db):
    m1, m2 = WorkModule(name="Alpha", user_id=admin.id), WorkModule(name="beta", user_id=admin.id)
    db.add_all([m1, m2])
    db.commit()
    a = _q(f, admin, "Sort one?", difficulty="hard")
    b = _q(f, admin, "Sort two?", difficulty="easy")
    c = _q(f, admin, "Sort three?", difficulty="medium")
    db.get(Question, a).module_id, db.get(Question, c).module_id = m2.id, m1.id
    db.commit()
    _set(db, c, "draft")

    def ids(sort):
        items = f.api("GET", f"/questions?q=Sort&status=all&sort={sort}", admin).json()["items"]
        return [i["id"] for i in items]
    assert ids("module") == [b, c, a] and ids("-module") == [a, c, b]
    assert ids("status")[0] == c and ids("difficulty") == [b, c, a]
    row = next(i for i in f.api("GET", "/questions?q=Sort one", admin).json()["items"])
    assert row["module_name"] == "beta" and len(row["options"]) == 2 and row["usage_count"] == 0


def test_removing_questions_refills_the_module_pools(f, admin, db, monkeypatch):
    from app.modules.module_exams import service as module_exams
    m = WorkModule(name="Refill", user_id=admin.id)
    db.add(m)
    db.commit()
    a, b, c = (_q(f, admin, f"Pool {i}?") for i in range(3))
    for i in (a, b):
        db.get(Question, i).module_id = m.id
    db.commit()
    seen = []
    monkeypatch.setattr(module_exams, "on_module_changed", lambda _db, mid, actor: seen.append((mid, actor)))
    _bulk(f, admin, {"action": "archive", "ids": [a, c]})
    f.api("POST", f"/questions/{b}/archive", admin)
    assert seen == [(m.id, admin.id)] * 2
