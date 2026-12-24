"""Evaluation results: totals, correct/incorrect/unanswered, module- and skill-wise breakdown from mapped questions
only, multi-select exact vs partial, negative marking with raw vs credited score (D-007), idempotent scoring."""
from sqlalchemy import func, select

from app.core import clock
from app.models import EvaluationResult, Question, Skill, WorkModule
from app.modules.evaluation import service as evaluation

from .conftest import ist


def _take(f, admin, emp, qids, picks, **settings):
    """picks: position -> list of option indexes (missing = unanswered)."""
    clock.set_now(ist(2026, 12, 7, 17, 0))
    a = f.assessment(admin, qids, [emp.id], **settings)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    hdr = {"X-Exam-Session": st["session_token"]}
    for pos, idxs in picks.items():
        q = st["questions"][pos]
        f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", emp, 200, headers=hdr,
              json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][i]["id"] for i in idxs]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", emp, 200, headers=hdr)
    return st["attempt"]["id"], inst


def test_full_breakdown_and_unmapped_questions_excluded(f, admin, db):
    emp = f.user("b@test.local", "Breakdown Person")
    aws, linux = Skill(name="AWS"), Skill(name="Linux")
    db.add_all([aws, linux])
    db.commit()
    mod = WorkModule(user_id=emp.id, name="Deploys", status="active")
    db.add(mod)
    db.commit()
    q1 = f.question(admin, "aws q", ["A", "B"], [0], marks=2, skill_id=aws.id)
    q2 = f.question(admin, "linux q", ["A", "B"], [0], marks=2, skill_id=linux.id)
    q3 = f.question(admin, "unmapped q", ["A", "B"], [0], marks=1)
    q4 = f.question(admin, "skipped q", ["A", "B"], [0], marks=1, skill_id=aws.id)
    db.get(Question, q1["id"]).module_id = mod.id
    db.commit()
    aid, _ = _take(f, admin, emp, [q1["id"], q2["id"], q3["id"], q4["id"]], {0: [0], 1: [1], 2: [0]})
    r = f.api("GET", f"/my/results/{aid}", emp, 200).json()
    assert (r["max_score"], r["score"], r["correct_count"], r["wrong_count"], r["unanswered_count"]) == (6, 3, 2, 1, 1)
    assert r["percentage"] == 50.0 and r["passed"] is True and r["credited_score"] == 3 and r["raw_score"] == 3
    skills = {x["name"]: x for x in r["skill_breakdown"] if x["skill_id"]}
    assert skills["AWS"]["earned"] == 2 and skills["AWS"]["max"] == 3 and skills["AWS"]["questions"] == 2
    assert skills["Linux"]["earned"] == 0 and skills["Linux"]["max"] == 2
    mods = [x for x in r["module_breakdown"] if x["module_id"]]
    assert len(mods) == 1 and mods[0]["name"] == "Deploys" and mods[0]["max"] == 2 and mods[0]["questions"] == 1
    review = f.api("GET", f"/attempts/{aid}/review", admin, 200).json()
    assert review["skill_breakdown"] == r["skill_breakdown"] and review["module_breakdown"] == r["module_breakdown"]


def test_negative_total_raw_vs_credited(f, admin, db):
    emp = f.user("n@test.local", "Negative Person")
    q1 = f.question(admin, "neg one", ["A", "B", "C"], [0], marks=1, negative=0.25)
    q2 = f.question(admin, "neg two", ["A", "B", "C"], [0], marks=1, negative=0.25)
    aid, _ = _take(f, admin, emp, [q1["id"], q2["id"]], {0: [1]}, negative_marking=True, pass_percentage=50)
    r = f.api("GET", f"/my/results/{aid}", emp, 200).json()
    assert r["raw_score"] == -0.25 and r["score"] == -0.25  # scoring rules unchanged
    assert r["credited_score"] == 0 and r["percentage"] == 0 and r["passed"] is False
    assert r["scoring_rules"]["negative_marking"] is True and any("below zero" in x for x in r["scoring_rules"]["lines"])
    lst = f.api("GET", "/my/results", emp, 200).json()
    assert lst[0]["raw_score"] == -0.25 and lst[0]["credited_score"] == 0
    adm = f.api("GET", "/results?page=1", admin, 200).json()["items"][0]
    assert adm["raw_score"] == -0.25 and adm["credited_score"] == 0


def test_multi_select_exact_vs_partial_and_idempotent(f, admin, db):
    emp = f.user("m@test.local", "Multi Person")
    q = f.question(admin, "pick two", ["W", "X", "Y", "Z"], [0, 1], qtype="multiple", marks=2, negative=0)
    aid, _ = _take(f, admin, emp, [q["id"]], {0: [0]}, multi_select={"mode": "partial", "wrong_penalty": 1.0})
    assert f.api("GET", f"/my/results/{aid}", emp, 200).json()["score"] == 1.0  # half the correct options
    emp2 = f.user("m2@test.local", "Multi Exact")
    q2 = f.question(admin, "pick two exact", ["W", "X", "Y", "Z"], [0, 1], qtype="multiple", marks=2, negative=0)
    aid2, _ = _take(f, admin, emp2, [q2["id"]], {0: [0]}, multi_select={"mode": "exact", "wrong_penalty": 1.0})
    assert f.api("GET", f"/my/results/{aid2}", emp2, 200).json()["score"] == 0
    # Re-evaluating never creates a second result or changes the score.
    evaluation.evaluate_pending(db)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(EvaluationResult).where(EvaluationResult.attempt_id == aid)) == 1


def test_chosen_questions_keep_the_order_they_were_chosen_in(f, admin):
    emp = f.user("order@test.local", "Order Person")
    qs = [f.question(admin, f"q{i}", ["A", "B"], [0])["id"] for i in range(4)]
    chosen = [qs[2], qs[0], qs[3], qs[1]]
    aid, _ = _take(f, admin, emp, chosen, {})
    paper = f.api("GET", f"/my/results/{aid}", emp, 200).json()
    assert paper["unanswered_count"] == 4
    from app.models import AttemptQuestion
    rows = sorted(f.db.scalars(select(AttemptQuestion).where(AttemptQuestion.attempt_id == aid)), key=lambda x: x.position)
    assert [r.question_id for r in rows] == chosen
