"""Create or reuse (idempotent) the QA fixtures for the scheduling / examination lifecycle tests on the gate stack.

Creates, only through the public API (except reading the activation link, see below):
  * department "QA Automation" and skill "QA-Scheduling Skill";
  * QA people qa.sched1..5, qa.proctor (active), qa.inactive (activated then deactivated) and qa.pending
    (invitation never accepted) @qa.itap.local, all in the QA department;
  * 32 active objective questions (8 single, 6 multiple, 6 true/false, 6 scenario, 6 situation) for the QA skill
    plus one deliberate re-ordered-option duplicate of QA-Q01 (used by the zero-overlap test);
  * assessments QA-SCH-01 ... QA-SCH-14 (definitions; published except SCH-09, which is deliberately too small for
    unique papers).

Passwords: QA accounts are activated through the supported invitation path. ``POST /employees`` queues the
invitation e-mail (no SMTP on the gate); the activation link inside that queued e-mail is read from
``email_notification_jobs`` and posted to ``POST /auth/activate`` with the demo password (SEED_ADMIN_PASSWORD from
.env, never printed). No password hash is written directly.

Every object is looked up by name / e-mail first, so running this twice creates nothing the second time.

Usage (from backend/):  python -m scripts.qa.setup_scheduling_test [--api URL] [--twice]
"""
from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.qa.qa_common import (QA_DEPT, QA_DOMAIN, QA_PREFIX, QA_SKILL, Api, base_args, gate_db_url,  # noqa: E402
                                  password, session_factory, write_json)

PEOPLE = [  # (local part, full name, kind)
    ("qa.sched1", "QA Sched One", "active"),
    ("qa.sched2", "QA Sched Two", "active"),
    ("qa.proctor", "QA Proctor", "active"),
    ("qa.sched3", "QA Sched Three", "active"),
    ("qa.sched4", "QA Sched Four", "active"),
    ("qa.sched5", "QA Sched Five", "active"),
    ("qa.inactive", "QA Deactivated", "inactive"),
    ("qa.pending", "QA Pending Invite", "pending"),
]
QTYPES = [("single", 8), ("multiple", 6), ("true_false", 6), ("scenario", 6), ("situation", 6)]


def email(local: str) -> str:
    return f"{local}@{QA_DOMAIN}"


# (code, name suffix, mode, settings overrides, count per paper)
CATALOGUE = [
    ("SCH-01", "Immediate Test", "normal", {"duration_minutes": 10, "reminders_minutes": []}, 5),
    ("SCH-02", "Future Publication", "normal", {"duration_minutes": 5, "reminders_minutes": [2]}, 5),
    ("SCH-03", "Daily Recurring", "normal", {"duration_minutes": 15, "reminders_minutes": [60]}, 5),
    ("SCH-04", "Weekly Recurring", "normal", {"duration_minutes": 15, "reminders_minutes": [60]}, 5),
    ("SCH-05", "Monthly Recurring", "normal", {"duration_minutes": 15, "reminders_minutes": [60]}, 5),
    ("SCH-06", "Custom Interval", "normal", {"duration_minutes": 15, "reminders_minutes": [60]}, 5),
    ("SCH-07", "Reschedule Target", "normal", {"duration_minutes": 20, "reminders_minutes": [60, 30]}, 5),
    ("SCH-08", "Cancellation Target", "normal", {"duration_minutes": 20, "reminders_minutes": [60, 30]}, 5),
    ("SCH-09", "Unique Shortage", "normal", {"duration_minutes": 20, "paper_mode": "unique", "reminders_minutes": []}, 6),
    ("SCH-10", "Proctored Default", "proctored", {"duration_minutes": 15, "reminders_minutes": []}, 5),
    ("SCH-11", "Proctored Explicit Policy", "proctored", {
        "duration_minutes": 15, "reminders_minutes": [],
        "security": {"auto_submit": True, "max_tab_switches": None,
                     "policy": {"tab_switch": ["warn", "final_warn", "submit"]}}}, 5),
    ("SCH-12", "Unique Papers", "normal", {"duration_minutes": 20, "paper_mode": "unique", "reminders_minutes": []}, 4),
    ("SCH-13", "Two Minute", "normal", {"duration_minutes": 2, "reminders_minutes": []}, 3),
    ("SCH-14", "Window First", "normal", {"duration_minutes": 30, "reminders_minutes": []}, 5),
]


def assessment_name(code: str) -> str:
    return f"{QA_PREFIX}{code} " + next(c[1] for c in CATALOGUE if c[0] == code)


# --------------------------------------------------------------------------- ensure_* helpers (idempotent)

def ensure_department(api: Api, log: dict) -> int:
    for d in api.get("/departments", params={"include_inactive": True, "q": QA_DEPT}).json():
        if d["name"] == QA_DEPT:
            log["reused"].append("department")
            return d["id"]
    d = api.post("/departments", json={"name": QA_DEPT, "description": "QA automation fixtures (safe to remove)"},
                 expect=201).json()
    log["created"].append("department")
    return d["id"]


def ensure_skill(api: Api, log: dict) -> int:
    for s in api.get("/skills", params={"include_inactive": True, "q": QA_SKILL}).json():
        if s["name"] == QA_SKILL:
            log["reused"].append("skill")
            return s["id"]
    s = api.post("/skills", json={"name": QA_SKILL, "description": "QA automation skill"}, expect=201).json()
    log["created"].append("skill")
    return s["id"]


def _find_user(api: Api, addr: str) -> dict | None:
    page = api.get("/employees", params={"q": addr, "page_size": 20, "status": "active,inactive,invited"}).json()
    return next((e for e in page["items"] if e["email"].lower() == addr.lower()), None)


def _activation_token(sf, user_id: int) -> str | None:
    from sqlalchemy import text
    with sf() as db:
        row = db.execute(text("SELECT context FROM email_notification_jobs WHERE user_id=:u AND template_code="
                              "'invitation' ORDER BY id DESC LIMIT 1"), {"u": user_id}).first()
    if not row:
        return None
    ctx = row[0] if isinstance(row[0], dict) else {}
    link = ctx.get("link") or ""
    return (parse_qs(urlparse(link).query).get("token") or [None])[0]


def ensure_person(api: Api, sf, dept_id: int, local: str, name: str, kind: str, log: dict) -> dict:
    addr = email(local)
    emp = _find_user(api, addr)
    if emp is None:
        emp = api.post("/employees", json={"full_name": name, "email": addr, "department_id": dept_id,
                                          "roles": ["employee"], "send_invite": True}, expect=201).json()
        log["created"].append(addr)
    else:
        log["reused"].append(addr)
    if kind in ("active", "inactive") and emp["status"] == "invited":
        tok = _activation_token(sf, emp["id"])
        r = api.post("/auth/activate", who=None, json={"token": tok or "-", "password": password()}) if tok else None
        if r is None or r.status_code != 200:  # link used/expired: issue a fresh one through the API and retry
            api.post(f"/employees/{emp['id']}/resend-invite", expect=200)
            tok = _activation_token(sf, emp["id"])
            api.post("/auth/activate", who=None, json={"token": tok, "password": password()}, expect=200)
        log["activated"].append(addr)
        emp = _find_user(api, addr)
    if kind == "inactive" and emp["status"] != "inactive":
        api.post(f"/employees/{emp['id']}/deactivate", expect=200)
        emp = _find_user(api, addr)
    return {"id": emp["id"], "email": addr, "status": emp["status"], "kind": kind}


def _question_body(i: int, qtype: str, skill_id: int) -> dict:
    title = f"{QA_PREFIX}Q{i:02d} [{qtype}] scheduling lifecycle check number {i}"
    body = {"qtype": qtype, "title": title, "skill_id": skill_id, "difficulty": "medium", "marks": 1,
            "negative_marks": 0, "explanation": "QA fixture", "tags": ["qa-automation"]}
    if qtype == "true_false":
        body["options"] = [{"text": "True", "is_correct": i % 2 == 0}, {"text": "False", "is_correct": i % 2 == 1}]
    elif qtype == "multiple":
        body["options"] = [{"text": f"Q{i} option {c}", "is_correct": c in "AC"} for c in "ABCD"]
    else:
        body["options"] = [{"text": f"Q{i} option {c}", "is_correct": c == "B"} for c in "ABCD"]
    if qtype in ("scenario", "situation"):
        body["scenario"] = f"QA {qtype} context {i}: a scheduled assessment must open exactly on time."
    return body


def ensure_questions(api: Api, skill_id: int, log: dict) -> dict:
    have = api.get("/questions", params={"skill_id": skill_id, "status": "all", "page_size": 200}).json()["items"]
    by_title: dict[str, list[dict]] = {}
    for q in have:
        by_title.setdefault(q["title"], []).append(q)
    ids, i = [], 0
    for qtype, n in QTYPES:
        for _ in range(n):
            i += 1
            body = _question_body(i, qtype, skill_id)
            got = [q for q in by_title.get(body["title"], []) if q["status"] == "active"]
            if got:
                ids.append(min(q["id"] for q in got))
                continue
            ids.append(api.post("/questions", json=body, expect=201).json()["id"])
            log["created"].append(f"question Q{i:02d}")
    # The re-ordered-option duplicate of Q01: the bank refuses it without allow_duplicate (fingerprint ignores
    # option order); with allow_duplicate it exists, but allocation must treat it as the same question.
    dup_title = _question_body(1, "single", skill_id)["title"]
    dups = [q for q in by_title.get(dup_title, []) if q["id"] != ids[0]]
    if dups:
        dup_id, refused = dups[0]["id"], None
    else:
        body = _question_body(1, "single", skill_id)
        body["options"] = list(reversed(body["options"]))
        refused = api.post("/questions", json=body).status_code
        dup_id = api.post("/questions", json={**body, "allow_duplicate": True}, expect=201).json()["id"]
        log["created"].append("question Q01 duplicate (re-ordered options)")
    return {"ids": ids, "duplicate_id": dup_id, "duplicate_without_flag_status": refused}


def ensure_assessments(api: Api, dept_id: int, skill_id: int, log: dict, only: set[str] | None = None) -> dict:
    existing = {a["name"]: a for a in api.get("/assessments", params={"q": QA_PREFIX + "SCH-"}).json()}
    out = {}
    for code, suffix, mode, settings, count in CATALOGUE:
        if only and code not in only:
            continue
        name = f"{QA_PREFIX}{code} {suffix}"
        a = existing.get(name)
        if a is None:
            s = {"blueprint": [{"skill_id": skill_id, "count": count}], "shuffle_questions": True,
                 "shuffle_options": True, "max_attempts": 1, "result_policy": "immediate", "pass_percentage": 50,
                 "negative_marking": False, "timezone": "Asia/Kolkata", **settings}
            a = api.post("/assessments", json={"name": name, "description": f"QA automation {code}", "kind": "custom",
                                               "department_id": dept_id, "mode": mode, "settings": s,
                                               "targets": {"department_ids": [dept_id]}}, expect=201).json()
            log["created"].append(name)
        else:
            log["reused"].append(name)
        if code != "SCH-09" and a["status"] != "published":
            a = api.post(f"/assessments/{a['id']}/publish", expect=200).json()
            log["published"].append(name)
        out[code] = {"id": a["id"], "name": name, "mode": a["mode"], "status": a["status"]}
    return out


def qa_counts(sf) -> dict:
    """Row counts of everything the setup owns (used to prove idempotency)."""
    from sqlalchemy import text
    q = {
        "departments": "SELECT count(*) FROM departments WHERE name = :dept",
        "skills": "SELECT count(*) FROM skills WHERE name = :skill",
        "users": "SELECT count(*) FROM users WHERE email LIKE :dom",
        "questions": "SELECT count(*) FROM questions WHERE skill_id IN (SELECT id FROM skills WHERE name = :skill)",
        "assessments": "SELECT count(*) FROM assessments WHERE name LIKE 'QA-SCH-%'",
        "assessment_versions": "SELECT count(*) FROM assessment_versions WHERE assessment_id IN "
                               "(SELECT id FROM assessments WHERE name LIKE 'QA-SCH-%')",
        "invitation_emails": "SELECT count(*) FROM email_notification_jobs WHERE template_code='invitation' AND "
                             "user_id IN (SELECT id FROM users WHERE email LIKE :dom)",
    }
    with sf() as db:
        return {k: db.execute(text(v), {"dept": QA_DEPT, "skill": QA_SKILL, "dom": f"%@{QA_DOMAIN}"}).scalar()
                for k, v in q.items()}


def run(api: Api, sf, only_assessments: set[str] | None = None, people: list | None = None) -> dict:
    log = {"created": [], "reused": [], "activated": [], "published": []}
    dept = ensure_department(api, log)
    skill = ensure_skill(api, log)
    persons = {loc: ensure_person(api, sf, dept, loc, name, kind, log) for loc, name, kind in (people or PEOPLE)}
    questions = ensure_questions(api, skill, log)
    assessments = ensure_assessments(api, dept, skill, log, only_assessments)
    state = {"department_id": dept, "skill_id": skill, "people": persons, "questions": questions,
             "assessments": assessments}
    return {"state": state, "log": log, "counts": qa_counts(sf)}


def main() -> None:
    p = base_args("Create or reuse the QA scheduling fixtures on the gate stack")
    p.add_argument("--twice", action="store_true", help="run twice and prove nothing is duplicated")
    args = p.parse_args()
    sf = session_factory(gate_db_url(args.allow_db))
    api = Api(args.api)
    first = run(api, sf)
    print("setup #1:", {k: len(v) for k, v in first["log"].items()}, "counts:", first["counts"])
    out = {"first": {"log": first["log"], "counts": first["counts"]}}
    if args.twice:
        second = run(api, sf)
        print("setup #2:", {k: len(v) for k, v in second["log"].items()}, "counts:", second["counts"])
        same = first["counts"] == second["counts"] and not second["log"]["created"]
        print("IDEMPOTENT" if same else "NOT IDEMPOTENT")
        out["second"] = {"log": second["log"], "counts": second["counts"], "idempotent": same}
    write_json("qa_setup_state.json", first["state"])
    write_json("qa_setup_runs.json", out)


if __name__ == "__main__":
    main()
