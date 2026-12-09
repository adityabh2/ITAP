"""Exam Studio questions: level (from designation, overridable), structured "Questions needed" with fixes,
hand-picked questions, template level / best_for."""
import pytest

from app.modules.assessments.levels import LEVELS, level_from_proficiency, level_mix

from .test_dashboards_v2 import _setup


def _designation(f, admin, name, comps):
    d = f.api("POST", "/designations", admin, 201, json={"name": name}).json()
    f.api("PUT", f"/designations/{d['id']}/competencies", admin, 200,
          json=[{"skill_id": s, "required_level": lvl} for s, lvl in comps])
    return d


# --------------------------------------------------------------------------- Task 1: levels


def test_level_mix_table():
    assert level_mix("foundation") == {"easy": 0.60, "medium": 0.30, "hard": 0.10}
    assert level_mix("intermediate") == {"easy": 0.30, "medium": 0.50, "hard": 0.20}
    assert level_mix("advanced") == {"easy": 0.15, "medium": 0.45, "hard": 0.40}
    assert level_mix("expert") == {"easy": 0.05, "medium": 0.35, "hard": 0.60}
    assert list(LEVELS) == ["foundation", "intermediate", "advanced", "expert"]


@pytest.mark.parametrize("avg,level", [(1, "foundation"), (2, "foundation"), (2.5, "intermediate"), (3, "intermediate"),
                                       (3.5, "advanced"), (4, "advanced"), (5, "expert")])
def test_proficiency_to_level(avg, level):
    assert level_from_proficiency(avg) == level


def test_designation_profile_suggests_highest(f, admin, db):
    o = _setup(f, admin, db)
    junior = _designation(f, admin, "Junior Ops", [(o["linux"]["id"], 2)])
    senior = _designation(f, admin, "Senior Ops", [(o["linux"]["id"], 4)])
    out = f.api("GET", f"/assessment-templates/designation-profile?designation_ids={junior['id']},{senior['id']}",
                admin, 200).json()
    assert out["suggested_level"] == "advanced"
    assert [s["id"] for s in out["skills"]] == [o["linux"]["id"]]
    assert out["skills"][0]["required_level"] == 4
    assert "Senior Ops" in out["basis"]


def test_designation_profile_without_competencies(f, admin, db):
    _setup(f, admin, db)
    d = f.api("POST", "/designations", admin, 201, json={"name": "Intern"}).json()
    out = f.api("GET", f"/assessment-templates/designation-profile?designation_ids={d['id']}", admin, 200).json()
    assert out["suggested_level"] is None and out["skills"] == []


def test_designation_profile_needs_manage(f, admin, db):
    o = _setup(f, admin, db)
    d = f.api("POST", "/designations", admin, 201, json={"name": "Ops"}).json()
    f.api("GET", f"/assessment-templates/designation-profile?designation_ids={d['id']}", o["emp"], 403)


# --------------------------------------------------------------------------- Task 2: level / allow_repeats / best_for

def _bank(f, admin, skill_id, easy=0, medium=0, hard=0, prefix="Q"):
    ids = []
    for diff, n in (("easy", easy), ("medium", medium), ("hard", hard)):
        ids += [f.question(admin, f"{prefix} {diff} {i}", ["Right", "Wrong"], [0], skill_id=skill_id, difficulty=diff)["id"]
                for i in range(n)]
    return ids


def test_system_templates_have_level_and_best_for(f, admin, db):
    _setup(f, admin, db)
    out = {t["key"]: t for t in f.api("GET", "/assessment-templates", admin, 200).json()}
    assert all(t["level"] in LEVELS and t["best_for"] for k, t in out.items() if t["builtin"])
    assert out["weekly_knowledge"]["level"] == "foundation"
    assert out["technical"]["level"] == "advanced"
    assert out["weekly_knowledge"]["mix_shares"] == level_mix("foundation")
    assert not out["weekly_knowledge"]["customised"]


def test_level_sets_mix_when_mix_absent(f, admin, db):
    _setup(f, admin, db)
    t = f.api("PUT", "/assessment-templates/custom", admin, 200, json={"level": "expert"}).json()
    assert t["level"] == "expert" and t["mix_shares"] == level_mix("expert")


def test_explicit_mix_wins_over_level(f, admin, db):
    _setup(f, admin, db)
    t = f.api("PUT", "/assessment-templates/custom", admin, 200,
              json={"level": "expert", "mix": {"easy": 1, "medium": 0, "hard": 0}}).json()
    assert t["level"] == "expert" and t["mix_shares"] == {"easy": 1.0, "medium": 0.0, "hard": 0.0}


def test_best_for_is_editable(f, admin, db):
    _setup(f, admin, db)
    t = f.api("PUT", "/assessment-templates/custom", admin, 200, json={"best_for": "New starters in support"}).json()
    assert t["best_for"] == "New starters in support"
    f.api("PUT", "/assessment-templates/custom", admin, 422, json={"best_for": "x" * 121})


def test_quick_create_stores_level_and_allow_repeats(f, admin, db):
    from app.models import Assessment
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], easy=6, medium=4, hard=2)
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "weekly_knowledge", "name": "Lvl", "skill_ids": [o["linux"]["id"]], "user_ids": [o["emp"].id],
        "publish_mode": "draft", "level": "advanced", "allow_repeats": True}).json()
    s = db.get(Assessment, out["assessment_id"]).settings
    assert s["level"] == "advanced" and s["allow_repeats"] is True


# --------------------------------------------------------------------------- Task 3: precheck and fixes

def _served(f, admin, user, qids):
    """`user` sits an exam with exactly these questions, so they count as already seen."""
    a = f.assessment(admin, qids, [user.id])
    inst = f.schedule_once(admin, a["id"], "2026-12-14T10:00", 120)
    f.api("POST", f"/instances/{inst['id']}/start-now", admin, 200)
    f.api("POST", f"/exams/{inst['id']}/start", user, 200)


def _pc(f, admin, **kw):
    body = {"template": "custom", "questions": 4, "unique_papers": True, "level": "intermediate", **kw}
    return f.api("POST", "/assessment-templates/precheck", admin, 200, json=body).json()


@pytest.fixture
def seen(f, admin, db):
    o = _setup(f, admin, db)
    sid = o["linux"]["id"]
    ids = _bank(f, admin, sid, easy=5, medium=5)
    _served(f, admin, o["emp"], ids[:5])  # emp has had every easy question
    return o, sid, ids


def test_precheck_ok_when_pool_suffices(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], easy=5, medium=5)
    out = _pc(f, admin, skill_ids=[o["linux"]["id"]], user_ids=[o["emp"].id, o["tester"].id])
    assert out["ok"] is True and out["fixes"] == []


def test_precheck_history_shortfall(f, admin, seen):
    o, sid, _ = seen
    out = _pc(f, admin, skill_ids=[sid], user_ids=[o["emp"].id], questions=10)
    assert out["ok"] is False
    assert out["excluded_seen"] == 5
    assert out["people"] == ["Dev Employee"]
    kinds = {x["kind"]: x for x in out["fixes"]}
    assert "allow_repeats" in kinds and "generate" in kinds and "choose" in kinds
    assert kinds["lower"]["value"] == 5
    assert "shared_paper" not in kinds
    assert out["message"].startswith("Questions needed: ") and "Dev Employee already saw them" in out["message"]


def test_allow_repeats_fix_resolves(f, admin, seen):
    o, sid, _ = seen
    assert _pc(f, admin, skill_ids=[sid], user_ids=[o["emp"].id], questions=10, allow_repeats=True)["ok"] is True


def test_shared_paper_fix_only_for_overlap(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], easy=5, medium=5)
    third = f.user("ops@test.local", "Ops Employee", department_id=o["devops"]["id"])
    out = _pc(f, admin, skill_ids=[o["linux"]["id"]], user_ids=[o["emp"].id, o["tester"].id, third.id], questions=4)
    assert out["ok"] is False and out["excluded_seen"] == 0
    assert "shared_paper" in {x["kind"] for x in out["fixes"]}
    assert _pc(f, admin, skill_ids=[o["linux"]["id"]], user_ids=[o["emp"].id, o["tester"].id, third.id],
               questions=4, unique_papers=False)["ok"] is True


def test_lower_not_offered_when_nothing_fits(f, admin, db):
    o = _setup(f, admin, db)
    out = _pc(f, admin, skill_ids=[o["linux"]["id"]], user_ids=[o["emp"].id])
    assert out["ok"] is False and "lower" not in {x["kind"] for x in out["fixes"]}


def test_difficulty_gap_is_advice(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], easy=5, medium=5)
    out = _pc(f, admin, skill_ids=[o["linux"]["id"]], user_ids=[o["emp"].id], questions=6,
              mix={"easy": 1, "medium": 0, "hard": 0})
    assert out["ok"] is True and out["advice"]


def test_quick_create_blocks_publish_but_saves_draft(f, admin, seen):
    o, sid, _ = seen
    body = {"template": "custom", "name": "Short", "skill_ids": [sid], "user_ids": [o["emp"].id], "question_count": 10}
    r = f.api("POST", "/assessments/quick-create", admin, 409, json={**body, "publish_mode": "now"}).json()
    assert r["detail"].startswith("Questions needed") and r["precheck"]["excluded_seen"] == 5
    d = f.api("POST", "/assessments/quick-create", admin, 201, json={**body, "publish_mode": "draft"}).json()
    assert d["status"] == "draft" and d["warning"]["ok"] is False


# --------------------------------------------------------------------------- Task 4: hand-picked questions

def test_quick_create_with_chosen_questions(f, admin, db):
    from app.models import Assessment
    o = _setup(f, admin, db)
    ids = _bank(f, admin, o["linux"]["id"], easy=2, medium=2)
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "weekly_knowledge", "name": "Picked", "question_ids": ids[:3], "user_ids": [o["emp"].id],
        "publish_mode": "draft"}).json()
    s = db.get(Assessment, out["assessment_id"]).settings
    assert s["question_ids"] == ids[:3] and s["paper_mode"] == "shared" and s["blueprint"] == []
    assert out["questions"] == 3


def test_chosen_inactive_question_refused(f, admin, db):
    o = _setup(f, admin, db)
    ids = _bank(f, admin, o["linux"]["id"], easy=2)
    f.api("POST", f"/questions/{ids[0]}/archive", admin, 200)
    r = f.api("POST", "/assessments/quick-create", admin, 409, json={
        "template": "weekly_knowledge", "name": "Picked", "question_ids": ids, "user_ids": [o["emp"].id]}).json()
    assert "Q easy 0" in r["detail"]


def test_chosen_seen_question_refused_without_repeats(f, admin, seen):
    o, sid, ids = seen
    body = {"template": "weekly_knowledge", "name": "Picked", "question_ids": [ids[0], ids[6]], "user_ids": [o["emp"].id]}
    r = f.api("POST", "/assessments/quick-create", admin, 409, json=body).json()
    assert "Dev Employee" in r["detail"] and "Q easy 0" in r["detail"]
    f.api("POST", "/assessments/quick-create", admin, 201, json={**body, "allow_repeats": True})


def test_seen_endpoint_counts(f, admin, seen):
    o, sid, ids = seen
    out = f.api("POST", "/assessment-templates/seen", admin, 200,
                json={"question_ids": [ids[0], ids[6]], "user_ids": [o["emp"].id, o["tester"].id]}).json()
    by = {x["question_id"]: x for x in out}
    assert by[ids[0]]["count"] == 1 and by[ids[0]]["seen_by"] == ["Dev Employee"]
    assert by[ids[6]]["count"] == 0
    f.api("POST", "/assessment-templates/seen", o["emp"], 403, json={"question_ids": [ids[0]], "user_ids": []})


# --------------------------------------------------------------------------- final review fixes

def test_chosen_seen_questions_save_as_draft_with_warning(f, admin, seen):
    o, sid, ids = seen
    body = {"template": "weekly_knowledge", "name": "Picked", "question_ids": [ids[0], ids[6]], "user_ids": [o["emp"].id],
            "publish_mode": "draft"}
    d = f.api("POST", "/assessments/quick-create", admin, 201, json=body).json()
    assert d["status"] == "draft" and d["warning"]["ok"] is False and "Dev Employee" in d["warning"]["message"]


def test_chosen_questions_on_repeating_schedule_need_repeats(f, admin, db):
    o = _setup(f, admin, db)
    ids = _bank(f, admin, o["linux"]["id"], easy=3)
    body = {"template": "weekly_knowledge", "name": "Weekly picked", "question_ids": ids, "user_ids": [o["emp"].id],
            "publish_mode": "schedule", "opens_at": "2026-12-20T10:00", "recurrence": "weekly"}
    r = f.api("POST", "/assessments/quick-create", admin, 409, json=body).json()
    assert "repeat" in r["detail"].lower()
    f.api("POST", "/assessments/quick-create", admin, 201, json={**body, "allow_repeats": True})


def test_quick_create_shortfall_skips_fix_search(f, admin, seen):
    o, sid, _ = seen
    body = {"template": "custom", "name": "Short", "skill_ids": [sid], "user_ids": [o["emp"].id], "question_count": 10,
            "publish_mode": "now"}
    r = f.api("POST", "/assessments/quick-create", admin, 409, json=body).json()
    assert r["detail"].startswith("Questions needed") and r["precheck"]["fixes"] == []
