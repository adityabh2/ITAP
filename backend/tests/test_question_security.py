"""Question-bank security: zero overlap inside a batch, per-person history across sessions (unique and shared papers),
duplicates that must not bypass either (shuffled options, re-punctuation, trivial rewording, revisions), honest
shortage messages, concurrency, read auditing, RBAC and answer-key confidentiality before submission."""
import random

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core import clock
from app.models import (AssessmentInstance, Attempt, AttemptQuestion, AuditLog, Question, QuestionAllocation, Skill)
from app.modules.question_allocation import identity
from app.modules.question_allocation import service as allocation

from .conftest import ist

# Long, mutually unrelated stems (>= 13 words) so a one-word edit stays above the 0.85 Jaccard threshold.
STEMS = [
    "which control prevents an attacker from replaying a captured session token against the payroll portal",
    "what should an engineer do first when a production database password appears in a public repository",
    "how does the warehouse team confirm that a pallet scanner firmware update was signed by the vendor",
    "when a customer disputes a refund older than ninety days which ledger entry must finance review first",
    "why does the network team rotate shared wireless keys whenever a contractor leaves the regional office",
    "where must a field technician record the serial number of a replaced meter before closing the ticket",
]
OPTIONS = [["Alpha choice", "Bravo choice", "Charlie choice", "Delta choice"],
           ["Echo answer", "Foxtrot answer", "Golf answer", "Hotel answer"],
           ["India item", "Juliet item", "Kilo item", "Lima item"],
           ["Mike pick", "November pick", "Oscar pick", "Papa pick"],
           ["Quebec opt", "Romeo opt", "Sierra opt", "Tango opt"],
           ["Uniform val", "Victor val", "Whiskey val", "Xray val"]]


@pytest.fixture()
def sec(db):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    sk = Skill(name="Security")
    db.add(sk)
    db.commit()
    return sk


def _q(f, admin, title, options, skill, correct=0, dup=False, status=201):
    body = {"qtype": "single", "title": title, "marks": 1, "negative_marks": 0, "skill_id": skill.id,
            "difficulty": "medium", "allow_duplicate": dup,
            "options": [{"text": o, "is_correct": i == correct} for i, o in enumerate(options)]}
    return f.api("POST", "/questions", admin, status, json=body).json()


def _bank(f, admin, skill, n=len(STEMS)):
    return [_q(f, admin, STEMS[i], OPTIONS[i], skill) for i in range(n)]


def _copies(f, admin, skill, i):
    """Three disguised copies of question i: shuffled options, re-punctuated/re-cased, one word changed."""
    opts = OPTIONS[i]
    shuffled = _q(f, admin, STEMS[i], [opts[2], opts[0], opts[3], opts[1]], skill, correct=1, dup=True)
    punct = _q(f, admin, STEMS[i].upper().replace(" ", "  ") + "?!", [o + "." for o in opts], skill, dup=True)
    words = STEMS[i].split()
    words[-1] = words[-1] + "s"  # one changed word out of 15+
    reworded = _q(f, admin, " ".join(words), list(reversed(opts)), skill, correct=3, dup=True)
    return [shuffled["id"], punct["id"], reworded["id"]]


def _people(f, n, prefix="sec"):
    return [f.user(f"{prefix}{i}@test.local", f"{prefix.title()} {i}") for i in range(n)]


def _assessment(f, admin, users, skill, count, publish=True, **settings):
    s = {"duration_minutes": 15, "paper_mode": "unique", "shuffle_questions": False, "shuffle_options": False,
         "reminders_minutes": [], "blueprint": [{"skill_id": skill.id, "count": count}], **settings}
    a = f.api("POST", "/assessments", admin, 201, json={"name": f"Sec {random.random()}", "settings": s,
                                                         "targets": {"user_ids": [u.id for u in users]}}).json()
    if publish:
        f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    return a


def _paper_ids(db, iid, uid):
    db.expire_all()
    return [r.question_id for r in db.scalars(select(QuestionAllocation).where(
        QuestionAllocation.instance_id == iid, QuestionAllocation.user_id == uid,
        QuestionAllocation.status == "reserved"))]


def _clusters(db, ids):
    cat = identity.catalog(db)
    return {cat.cluster(i) for i in ids}


def _take(f, emp, iid):
    st = f.api("POST", f"/exams/{iid}/start", emp, 200).json()
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", emp, 200, headers={"X-Exam-Session": st["session_token"]})
    return st


# --------------------------------------------------------------------------- identity


def test_identity_helpers_are_lexical_and_shared():
    from app.modules.module_exams import service as module_exams  # noqa: F401 - imports the shared helper
    from app.modules.questions import service as bank
    assert bank.fingerprint is identity.fingerprint
    assert identity.fingerprint("Q?", ["a", "b"]) == identity.fingerprint("q?", ["B", "A"])
    a, b = identity.stem_words(STEMS[0], None), identity.stem_words(STEMS[0].replace("payroll", "salary"), None)
    o = identity.option_words(OPTIONS[0])
    assert identity.near_identical(a, o, b, o)
    # A negation flips the meaning: never merged however similar the words are.
    c = identity.stem_words(STEMS[0].replace("prevents", "never prevents"), None)
    assert not identity.near_identical(a, o, c, o)
    # Different options: not the same question.
    assert not identity.near_identical(a, o, b, identity.option_words(OPTIONS[1]))
    pairs, truncated = identity.similar_pairs([a, b, c], max_comparisons=1)
    assert truncated and len(pairs) <= 1  # bounded work


# --------------------------------------------------------------------------- zero overlap in a batch


def test_zero_overlap_in_batch_and_disguised_copies_count_once(f, admin, db, sec):
    bank = _bank(f, admin, sec, 3)
    copies = {i: _copies(f, admin, sec, i) for i in range(3)}
    cat = identity.catalog(db)
    for i in range(3):
        assert {cat.cluster(x) for x in copies[i]} == {cat.cluster(bank[i]["id"])}
    users = _people(f, 3)
    a = _assessment(f, admin, users, sec, 1)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    papers = {u.id: _paper_ids(db, inst["id"], u.id) for u in users}
    assert all(len(p) == 1 for p in papers.values())
    assert len(_clusters(db, [q for p in papers.values() for q in p])) == 3  # three different questions
    rep = f.api("GET", f"/instances/{inst['id']}/allocation", admin, 200).json()
    assert rep["verification"]["ok"]
    # 12 rows in the bank but only 3 distinct questions: a fourth person cannot get a unique paper.
    four = _people(f, 4, "four")
    cap = f.api("POST", f"/assessments/{_assessment(f, admin, four, sec, 1, publish=False)['id']}/validate",
                admin, 200).json()["capacity"]
    assert not cap["ok"] and cap["eligible"] == 3


# --------------------------------------------------------------------------- history across sessions


def test_history_excludes_seen_questions_across_sessions_and_copies(f, admin, db, sec):
    bank = _bank(f, admin, sec, 4)
    emp = _people(f, 1)[0]
    a1 = _assessment(f, admin, [emp], sec, 2)
    i1 = f.schedule_once(admin, a1["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    _take(f, emp, i1["id"])
    seen = set(db.scalars(select(AttemptQuestion.question_id)))
    assert len(seen) == 2
    # Disguised copies (and a revision) of the seen questions are added to the bank.
    by_id = {q["id"]: i for i, q in enumerate(bank)}
    for qid in seen:
        _copies(f, admin, sec, by_id[qid])
    rev = next(iter(seen))
    body = f.api("GET", f"/questions/{rev}", admin, 200).json()
    f.api("PUT", f"/questions/{rev}", admin, 200, json={
        "qtype": "single", "title": body["title"] + " today", "skill_id": sec.id, "difficulty": "medium", "allow_duplicate": True,
        "marks": 1, "negative_marks": 0, "options": [{"text": o["text"], "is_correct": o["is_correct"]}
                                                     for o in body["options"]]})
    clock.set_now(ist(2026, 12, 8, 9, 0))
    a2 = _assessment(f, admin, [emp], sec, 2)
    i2 = f.schedule_once(admin, a2["id"], "2026-12-08T18:00", 60)
    second = _paper_ids(db, i2["id"], emp.id)
    assert len(second) == 2
    assert not _clusters(db, second) & _clusters(db, seen)
    assert set(second) == {q["id"] for q in bank} - seen
    # A third session: everything left is something this person already saw (or has reserved) -> refused at
    # publish time, with the exclusions counted.
    a3 = _assessment(f, admin, [emp], sec, 1, publish=False)
    r = f.api("POST", f"/assessments/{a3['id']}/publish", admin, 409).json()["detail"]
    assert "4 questions excluded because people already saw them" in r["message"]
    assert allocation.NEEDED in r["message"] and r["capacity"]["excluded"]["history"] == 4


def test_allow_repeats_opts_out(f, admin, db, sec):
    _bank(f, admin, sec, 2)
    emp = _people(f, 1)[0]
    a1 = _assessment(f, admin, [emp], sec, 2)
    i1 = f.schedule_once(admin, a1["id"], "2026-12-07T18:00", 60)
    first = _paper_ids(db, i1["id"], emp.id)
    assert len(first) == 2
    # Default: the only two questions are reserved for this person already -> the next session is short.
    a2 = _assessment(f, admin, [emp], sec, 2, publish=False)
    cap = f.api("POST", f"/assessments/{a2['id']}/validate", admin, 200).json()["capacity"]
    assert not cap["ok"] and cap["excluded"]["history"] == 2 and cap["history"] is True
    # allow_repeats: the same questions may be given again.
    a3 = _assessment(f, admin, [emp], sec, 2, allow_repeats=True)
    i3 = f.schedule_once(admin, a3["id"], "2026-12-08T18:00", 60)
    assert sorted(_paper_ids(db, i3["id"], emp.id)) == sorted(first)
    assert allocation.history_on({"allow_repeats": True}) is False
    assert allocation.history_on({"allow_repeats": True, "never_repeat": True}) is True
    assert allocation.history_on({}) is True


def test_shared_mode_history_and_allow_repeats(f, admin, db, sec):
    bank = _bank(f, admin, sec, 3)
    emp = _people(f, 1)[0]
    a1 = _assessment(f, admin, [emp], sec, 2, paper_mode="shared")
    i1 = f.schedule_once(admin, a1["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    _take(f, emp, i1["id"])
    seen = set(db.scalars(select(AttemptQuestion.question_id)))
    _copies(f, admin, sec, next(i for i, q in enumerate(bank) if q["id"] in seen))
    s = allocation.merged_settings({"paper_mode": "shared", "blueprint": [{"skill_id": sec.id, "count": 1}]})
    for _ in range(5):
        got = allocation.select_for_person(db, s, emp.id)
        assert len(got) == 1 and not _clusters(db, [q.id for q in got]) & _clusters(db, seen)
    s2 = {**s, "blueprint": [{"skill_id": sec.id, "count": 2}]}
    with pytest.raises(HTTPException) as e:
        allocation.select_for_person(db, s2, emp.id)
    assert e.value.status_code == 409 and "excluded because people already saw them" in e.value.detail
    assert len(allocation.select_for_person(db, {**s2, "allow_repeats": True}, emp.id)) == 2


# --------------------------------------------------------------------------- shortage


def test_shortage_blocks_and_explains_exclusions(f, admin, db, sec):
    _bank(f, admin, sec, 3)
    emp = _people(f, 1)[0]
    a1 = _assessment(f, admin, [emp], sec, 2)
    a2 = _assessment(f, admin, [emp], sec, 2)  # published while the pool still covered it
    f.schedule_once(admin, a1["id"], "2026-12-07T18:00", 60)  # two of the three are now reserved for emp
    inst = f.schedule_once(admin, a2["id"], "2026-12-08T18:00", 60)  # generation must not crash
    assert _paper_ids(db, inst["id"], emp.id) == []
    r = f.api("POST", f"/instances/{inst['id']}/allocation", admin, 409).json()["detail"]
    msg = r["message"]
    assert msg.startswith(allocation.NEEDED)
    assert "2 questions excluded because people already saw them" in msg and "allow_repeats" in msg
    assert r["capacity"]["rows"][0]["need"] == 2 and r["capacity"]["rows"][0]["have"] == 1
    assert db.scalar(select(QuestionAllocation.id).where(QuestionAllocation.instance_id == inst["id"])) is None
    # Managers are told, with the exclusion count.
    from app.models import Notification
    note = db.scalar(select(Notification).where(Notification.user_id == admin.id,
                                                Notification.title.like("Not enough questions%")))
    assert note and "excluded because people already saw them" in note.body


# --------------------------------------------------------------------------- concurrency


def test_concurrent_allocations_for_the_same_person_never_repeat(f, admin, db, Session, sec, monkeypatch):
    """Two sessions for the same person are allocated at the same time from a pool that only covers one of them.
    Without cross-session protection both would take the same questions; instead the history re-check refuses the
    stale allocation (SQLite) / row locks serialise them (PostgreSQL), and the retry is a shortage - never a repeat."""
    _bank(f, admin, sec, 2)
    emp = _people(f, 1)[0]
    a = [_assessment(f, admin, [emp], sec, 2) for _ in range(2)]  # both published before any paper exists
    insts = [f.schedule_once(admin, a[k]["id"], f"2026-12-0{8 + k}T18:00", 60) for k in range(2)]
    for i in insts:
        f.api("DELETE", f"/instances/{i['id']}/allocation", admin, 200)
    assert _paper_ids(db, insts[0]["id"], emp.id) == _paper_ids(db, insts[1]["id"], emp.id) == []
    real = allocation._build_papers
    state = {"done": False}
    postgres = db.bind.dialect.name == "postgresql"

    def racing(rules, pool, papers):
        # A has read the pool and everyone's history; B allocates the other session and commits before A writes.
        if not state["done"] and not postgres:
            state["done"] = True
            other = Session()
            try:
                allocation.allocate(other, other.get(AssessmentInstance, insts[1]["id"]), admin.id)
                other.commit()
            finally:
                other.close()
        return real(rules, pool, papers)

    monkeypatch.setattr(allocation, "_build_papers", racing)
    if not postgres:
        with pytest.raises(HTTPException) as e:
            allocation.allocate(db, db.get(AssessmentInstance, insts[0]["id"]), admin.id)
            db.commit()
        assert e.value.status_code == 409 and "concurrently" in str(e.value.detail)
        db.rollback()
        assert state["done"]
    else:
        allocation.allocate(db, db.get(AssessmentInstance, insts[1]["id"]), admin.id)
        db.commit()
    monkeypatch.setattr(allocation, "_build_papers", real)
    with pytest.raises(HTTPException) as e:  # the retry: everything left was already given to this person
        allocation.allocate(db, db.get(AssessmentInstance, insts[0]["id"]), admin.id)
    assert e.value.status_code == 409 and "already saw them" in e.value.detail["message"]
    db.rollback()
    p1, p2 = _paper_ids(db, insts[0]["id"], emp.id), _paper_ids(db, insts[1]["id"], emp.id)
    assert p1 == [] and len(p2) == 2


# --------------------------------------------------------------------------- read auditing and RBAC


def _audits(db, action):
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


def test_bank_reads_are_audited_and_employees_are_refused(f, admin, db, sec):
    bank = _bank(f, admin, sec, 2)
    emp = _people(f, 1)[0]
    before = len(_audits(db, "question.list"))
    f.api("GET", f"/questions?skill_id={sec.id}&page_size=10", admin, 200)
    rows = _audits(db, "question.list")
    assert len(rows) == before + 1  # once per request, not per question
    assert rows[-1].actor_id == admin.id and rows[-1].new_values["filters"]["skill_id"] == sec.id
    assert rows[-1].new_values["returned"] == 2
    f.api("GET", f"/questions/{bank[0]['id']}", admin, 200)
    view = _audits(db, "question.view")
    assert view and view[-1].entity_id == str(bank[0]["id"]) and view[-1].actor_id == admin.id
    f.api("GET", f"/questions/{bank[0]['id']}/history", admin, 200)
    assert len(_audits(db, "question.view")) == len(view) + 1

    a = _assessment(f, admin, [emp], sec, 1)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    f.api("GET", f"/instances/{inst['id']}/allocation/papers/{emp.id}", admin, 200)
    pv = _audits(db, "allocation.paper_view")
    assert pv and pv[-1].new_values["user_id"] == emp.id

    n_list, n_view, n_paper = len(_audits(db, "question.list")), len(_audits(db, "question.view")), len(pv)
    f.api("GET", "/questions", emp, 403)
    f.api("GET", f"/questions/{bank[0]['id']}", emp, 403)
    f.api("GET", f"/questions/{bank[0]['id']}/history", emp, 403)
    f.api("GET", "/questions/duplicates", emp, 403)
    f.api("GET", f"/instances/{inst['id']}/allocation/papers/{emp.id}", emp, 403)
    assert (len(_audits(db, "question.list")), len(_audits(db, "question.view")),
            len(_audits(db, "allocation.paper_view"))) == (n_list, n_view, n_paper)


# --------------------------------------------------------------------------- employee payloads


def _no_keys(text):
    assert "is_correct" not in text and "correct_option" not in text and '"correct"' not in text


def test_no_answer_keys_or_hidden_questions_before_submission(f, admin, db, sec):
    bank = _bank(f, admin, sec, 5)
    users = _people(f, 2)
    # A draft and a blocked question never reach an employee.
    draft = db.get(Question, bank[3]["id"])
    draft.status = "draft"
    db.commit()
    f.api("POST", f"/questions/{bank[4]['id']}/block", admin, 200)
    a = _assessment(f, admin, users, sec, 1)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    # Block a question after it was allocated: it is swapped out when the paper is opened.
    allocated = _paper_ids(db, inst["id"], users[0].id)[0]
    f.api("POST", f"/questions/{allocated}/block", admin, 200)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    for u in users:
        st = f.api("POST", f"/exams/{inst['id']}/start", u, 200)
        _no_keys(st.text)
        body = st.json()
        att = f.api("GET", f"/attempts/{body['attempt']['id']}", u, 200,
                    headers={"X-Exam-Session": body["session_token"]})
        _no_keys(att.text)
        served = set(db.scalars(select(AttemptQuestion.question_id).join(Attempt).where(Attempt.user_id == u.id)))
        assert served and not served & {bank[3]["id"], bank[4]["id"], allocated}
