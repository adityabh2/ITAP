"""TALVO brief §9: saving a question that is nearly the same as an existing one is refused with a warning; an
authorised user may override, and the override is audited. Exact duplicates were already refused."""
from sqlalchemy import select

from app.models import AuditLog

STEM = "Which HTTP status code should a REST API return when the client sends a request without valid authentication credentials"
OPTS = ["401 Unauthorized", "403 Forbidden", "404 Not Found", "500 Internal Server Error"]


def _body(title, options=OPTS, **kw):
    return {"qtype": "single", "title": title, "marks": 1, "negative_marks": 0, "difficulty": "medium",
            "options": [{"text": o, "is_correct": i == 0} for i, o in enumerate(options)], **kw}


def test_near_duplicate_is_refused_then_allowed_with_an_audited_override(f, admin, db):
    first = f.api("POST", "/questions", admin, 201, json=_body(STEM + "?")).json()
    reworded = STEM.replace("should a REST API return", "must a REST API return") + "?"
    r = f.api("POST", "/questions", admin, 409, json=_body(reworded, list(reversed(OPTS)))).json()
    assert "similar" in r["detail"].lower() and f"#{first['id']}" in r["detail"]

    made = f.api("POST", "/questions", admin, 201, json=_body(reworded, list(reversed(OPTS)), allow_duplicate=True)).json()
    log = db.scalar(select(AuditLog).where(AuditLog.action == "question.duplicate_override",
                                           AuditLog.entity_id == str(made["id"])))
    assert log is not None and log.actor_id == admin.id and log.new_values["similar_to"] == first["id"]


def test_different_questions_and_negated_stems_are_not_flagged(f, admin):
    f.api("POST", "/questions", admin, 201, json=_body(STEM + "?"))
    f.api("POST", "/questions", admin, 201, json=_body("Which HTTP method is idempotent and used to replace a resource?",
                                                       ["PUT", "POST", "PATCH", "CONNECT"]))
    # One changed word that is a negation flips the meaning: a different question, not a duplicate.
    f.api("POST", "/questions", admin, 201, json=_body(STEM.replace("should a REST API return", "should a REST API never return") + "?"))


def test_archived_or_rejected_questions_do_not_block(f, admin):
    first = f.api("POST", "/questions", admin, 201, json=_body(STEM + "?")).json()
    f.api("POST", "/questions/bulk-action", admin, 200, json={"action": "archive", "ids": [first["id"]]})
    f.api("POST", "/questions", admin, 201, json=_body(STEM.replace("should", "must") + "?"))


def test_exact_copy_override_is_audited_even_when_the_scenario_differs(f, admin, db):
    """The stored fingerprint ignores the scenario, the similarity check does not: either match is an override."""
    base = _body(STEM + "?", qtype="scenario", scenario="A mobile client calls the orders service at night.")
    first = f.api("POST", "/questions", admin, 201, json=base).json()
    other = {**base, "scenario": "Completely different background text about a payroll batch job that failed on Friday.",
             "allow_duplicate": True}
    made = f.api("POST", "/questions", admin, 201, json=other).json()
    log = db.scalar(select(AuditLog).where(AuditLog.action == "question.duplicate_override",
                                           AuditLog.entity_id == str(made["id"])))
    assert log is not None and log.new_values["similar_to"] == first["id"]


def test_exact_copy_of_a_question_pending_review_is_called_a_duplicate(f, admin, db):
    from app.models import Question
    first = f.api("POST", "/questions", admin, 201, json=_body(STEM + "?")).json()
    db.get(Question, first["id"]).status = "draft"
    db.commit()
    r = f.api("POST", "/questions", admin, 409, json=_body(STEM + "?")).json()
    assert r["detail"] == f"Duplicate of question #{first['id']}, which is pending review"
