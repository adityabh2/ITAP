"""The admin's performance view of one employee: every section, scope, flags only with integrity rights, and all
evaluated results (released or not) (plan 2026-12-07 dashboards, Task 5)."""
from .test_integrity_api import world  # noqa: F401  (fixture)
from .test_learning import org  # noqa: F401  (fixture)
from .test_modules_workflow import _sit_two, _two_skill_exam
from .test_personal_dashboard import _hidden_exam


def _perf(f, viewer, uid, expect=200):
    return f.api("GET", f"/employees/{uid}/performance", viewer, expect).json()


def test_profile_for_admin_has_all_sections(f, admin, db, org):  # noqa: F811
    a = _two_skill_exam(f, admin, org)
    aid = _sit_two(f, admin, org, a["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "wrong"})
    out = _perf(f, admin, org.priya.id)
    assert {"user", "summary", "marks", "skills", "monthly", "modules", "activity", "flags", "feedback"} <= set(out)
    assert out["user"]["id"] == org.priya.id and out["user"]["name"] == "Priya Raman"
    assert [p["attempt_id"] for p in out["marks"]["points"]] == [aid]
    assert out["summary"]["total_assessments"] == 1 and len(out["skills"]) == 2
    assert out["flags"] == [] and isinstance(out["activity"], list) and len(out["activity"]) <= 20
    assert {i["user_id"] for i in out["activity"] if i["user_id"]} <= {org.priya.id}


def test_profile_out_of_scope_403(f, admin, org):  # noqa: F811
    _perf(f, org.lead, org.omar.id, expect=403)    # Omar is in Platform, not the lead's Billing
    _perf(f, org.priya, org.raj.id, expect=403)    # employees have no access to others
    assert _perf(f, org.lead, org.raj.id)["user"]["id"] == org.raj.id


def test_profile_flags_hidden_without_integrity_view(f, admin, world):  # noqa: F811
    uid = world["ea"].id
    full = _perf(f, admin, uid)["flags"]
    assert len(full) == 1 and full[0]["stage"] == "new" and "severity" in full[0] and "evidence" not in full[0]
    pr = f.user("pr2@test.local", "Quinn Two", roles=("performance_reviewer",))
    assert _perf(f, pr, uid)["flags"] is None  # performance reviewer: no integrity.view
    ea = f.user("ea2@test.local", "Exa Min", roles=("assessment_manager",))
    assert len(_perf(f, ea, uid)["flags"]) == 1  # the examination administrator watches integrity
    assert _perf(f, world["head"], uid)["flags"][0]["id"] == world["inc"][uid]


def test_profile_counts_unreleased_for_admin(f, admin, db, org):  # noqa: F811
    h = _hidden_exam(f, admin, org)
    aid = _sit_two(f, admin, org, h["id"], "2026-12-07T10:00", {org.skill.id: "right", org.other_skill.id: "right"})
    assert f.api("GET", "/my/performance/marks", org.priya, 200).json()["points"] == []
    out = _perf(f, admin, org.priya.id)
    assert [p["attempt_id"] for p in out["marks"]["points"]] == [aid] and out["summary"]["total_assessments"] == 1
