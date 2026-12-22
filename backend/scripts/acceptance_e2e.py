"""Live end-to-end acceptance run (spec §32) against a running TALVO stack, in real time.

    python scripts/acceptance_e2e.py --api http://localhost:8001/api --db <DATABASE_URL> --admin-email ... (password from ADMIN_PASSWORD env)

It creates its own uniquely named department, people, skill, questions and assessments, so it can run against
a database that already holds data. The database URL is only used to read invitation tokens from queued e-mail
jobs (the same thing an employee would click in their inbox). Prints PASS/FAIL per check and exits non-zero on
any failure. Credentials are never printed.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import create_engine, text

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{' — ' + detail if detail else ''}", flush=True)
    return bool(ok)


class Client:
    def __init__(self, api: str, token: str | None = None):
        self.c = httpx.Client(base_url=api, timeout=60)
        self.h = {"Authorization": f"Bearer {token}"} if token else {}

    def __getattr__(self, method):
        def call(path, **kw):
            headers = {**self.h, **kw.pop("headers", {})}
            return getattr(self.c, method)(path, headers=headers, **kw)
        return call


def login(api: str, email: str, password: str) -> Client:
    r = httpx.post(f"{api}/auth/login", json={"email": email, "password": password}, timeout=30)
    r.raise_for_status()
    return Client(api, r.json()["access_token"])


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8001/api")
    ap.add_argument("--db", required=True)
    ap.add_argument("--admin-email", default="admin@itap.local")
    ap.add_argument("--worker-wait", type=int, default=20, help="seconds to allow the worker to react")
    args = ap.parse_args()
    admin_pw = os.environ["ADMIN_PASSWORD"]
    emp_pw = "Accept-" + uuid.uuid4().hex[:12] + "!"
    tag = uuid.uuid4().hex[:6]
    eng = create_engine(args.db)
    A = login(args.api, args.admin_email, admin_pw)

    # ---------------------------------------------------------------- 1. departments & employees
    d = A.post("/departments", json={"name": f"Acceptance {tag}", "description": "E2E"})
    check("1 department created", d.status_code == 201, str(d.status_code))
    dept = d.json()
    g = A.post("/designations", json={"name": f"Acceptance Engineer {tag}", "department_ids": [dept["id"]]})
    check("1 designation created", g.status_code == 201, str(g.status_code))
    desig = g.json()
    people = []
    for i in range(3):
        email = f"acc{i}.{tag}@acceptance.itap.local"
        r = A.post("/employees", json={"full_name": f"Acceptance Person {i} {tag}", "email": email, "employee_code": f"ACC-{tag}-{i}",
                                      "department_id": dept["id"], "designation_id": desig["id"]})
        if r.status_code != 201:
            check(f"1 employee {i} created", False, r.text[:200])
            return report()
        with eng.connect() as con:
            ctx = con.execute(text("select context from email_notification_jobs where to_email=:e and template_code='invitation' order by id desc limit 1"), {"e": email}).scalar()
        token = (ctx or {}).get("link", "").split("token=")[-1]
        act = httpx.post(f"{args.api}/auth/activate", json={"token": token, "password": emp_pw}, timeout=30)
        people.append({"id": r.json()["id"], "email": email, "activated": act.status_code == 200})
    check("1 employees invited and activated by e-mail link", all(p["activated"] for p in people), f"{len(people)} people")
    E = [login(args.api, p["email"], emp_pw) for p in people]

    # ---------------------------------------------------------------- 2. permissions
    check("2 employee cannot list employees", E[0].get("/employees?page=1").status_code == 403)
    check("2 employee cannot read another employee's profile", E[0].get(f"/employees/{people[1]['id']}").status_code in (403, 404))
    check("2 employee cannot create assessments", E[0].post("/assessments", json={"name": "x"}).status_code in (403, 422))

    # ---------------------------------------------------------------- 3. skills
    s = A.post("/skills", json={"name": f"Acceptance Linux {tag}", "default_required_level": 3})
    check("3 skill created", s.status_code == 201, str(s.status_code))
    skill = s.json()

    # ---------------------------------------------------------------- 5/8. manual questions, validation, duplicates
    def q(i, diff):
        return {"qtype": "single", "title": f"[{tag}] Linux question {i}: which command shows disk usage {i}?", "skill_id": skill["id"],
                "difficulty": diff, "marks": 1 if diff != "hard" else 2,
                "options": [{"text": f"df -h ({i})", "is_correct": True}, {"text": f"ls ({i})"}, {"text": f"top ({i})"}, {"text": f"ps ({i})"}]}
    made = [A.post("/questions", json=q(i, ["easy", "medium", "hard"][i % 3])) for i in range(18)]
    check("5 manual questions created", all(r.status_code == 201 for r in made), f"{sum(r.status_code == 201 for r in made)}/18")
    bad = A.post("/questions", json={**q(99, "easy"), "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": True}]})
    check("8 invalid answer key rejected (single with two correct)", bad.status_code == 422, str(bad.status_code))
    dup = A.post("/questions", json=q(0, "easy"))
    check("8 exact duplicate rejected", dup.status_code == 409, str(dup.status_code))
    reordered = q(0, "easy")
    reordered["options"] = list(reversed(reordered["options"]))
    dup2 = A.post("/questions", json=reordered)
    check("8 duplicate with reordered options rejected", dup2.status_code == 409, str(dup2.status_code))

    # ---------------------------------------------------------------- 9/10. unique papers + shortage blocking
    opens = (datetime.now(timezone.utc) + timedelta(minutes=2)).replace(second=0, microsecond=0)
    big = A.post("/assessments", json={
        "name": f"Acceptance shortage {tag}", "kind": "weekly", "mode": "normal", "department_id": dept["id"],
        "settings": {"duration_minutes": 5, "paper_mode": "unique", "blueprint": [{"skill_id": skill["id"], "count": 7}], "reminders_minutes": []},
        "targets": {"user_ids": [p["id"] for p in people]}})
    pub = A.post(f"/assessments/{big.json()['id']}/publish")
    check("10 publication blocked when the pool is short (3 × 7 > 18)", pub.status_code == 409, str(pub.status_code))
    cap = (pub.json().get("detail") or {}).get("capacity", {}) if pub.status_code == 409 else {}
    check("10 shortage reported with exact numbers", cap.get("required") == 21 and cap.get("eligible") == 18, f"required={cap.get('required')} eligible={cap.get('eligible')}")

    a = A.post("/assessments", json={
        "name": f"Acceptance unique {tag}", "kind": "weekly", "mode": "normal", "department_id": dept["id"],
        "settings": {"duration_minutes": 1, "paper_mode": "unique", "pass_percentage": 50, "negative_marking": False,
                     "blueprint": [{"skill_id": skill["id"], "difficulty": "easy", "count": 2}, {"skill_id": skill["id"], "difficulty": "medium", "count": 2},
                                   {"skill_id": skill["id"], "difficulty": "hard", "count": 2}], "reminders_minutes": []},
        "targets": {"user_ids": [p["id"] for p in people]}}).json()
    check("9 unique-paper assessment publishes", A.post(f"/assessments/{a['id']}/publish").status_code == 200)
    # Schedule rule times are wall-clock times in the given zone: pass UTC time with zone UTC.
    sc = A.post(f"/assessments/{a['id']}/schedules", json={"frequency": "once", "rule": {"once_at": opens.strftime("%Y-%m-%dT%H:%M"), "window_minutes": 30}, "timezone": "UTC"})
    check("11 one-off schedule created", sc.status_code == 201, sc.text[:150] if sc.status_code != 201 else "")
    inst = A.get(f"/instances?assessment_id={a['id']}").json()
    inst = inst["items"][-1] if isinstance(inst, dict) else inst[-1]
    rep = A.get(f"/instances/{inst['id']}/allocation").json()
    if not rep["papers"]:
        rep = A.post(f"/instances/{inst['id']}/allocation").json()
    ids = []
    for p in rep["papers"]:
        paper = A.get(f"/instances/{inst['id']}/allocation/papers/{p['user_id']}").json()
        ids += [x["question_id"] for x in paper]
        check(f"9 paper for {p['name'][-12:]} has 6 questions and no answer keys", len(paper) == 6 and not any("is_correct" in x or "options" in x for x in paper))
    check("9 zero overlap across all papers", len(ids) == len(set(ids)) == 18, f"{len(ids)} allocated, {len(set(ids))} distinct")
    check("9 server verification passes", bool(rep.get("verification") and rep["verification"]["ok"]))

    # ---------------------------------------------------------------- 13. early access prevented
    early = E[0].post(f"/exams/{inst['id']}/start")
    check("13 employee cannot start before opening time", early.status_code == 409, str(early.status_code))
    wait = (datetime.fromisoformat(inst["opens_at"]) - datetime.now(timezone.utc)).total_seconds() + 2
    print(f"    waiting {wait:.0f}s for the exam to open…", flush=True)
    time.sleep(max(0, wait))

    # ---------------------------------------------------------------- 14–17, 19. exam engine in real time
    st = E[0].post(f"/exams/{inst['id']}/start")
    check("13 exam opens at the configured time", st.status_code == 200, str(st.status_code))
    s0 = st.json()
    att, tok = s0["attempt"], {"X-Exam-Session": s0["session_token"]}
    qs = s0["questions"]
    deadline = datetime.fromisoformat(att["deadline_at"])
    started = datetime.fromisoformat(att["started_at"])
    check("15 deadline = start + duration (1 min), no grace", abs((deadline - started).total_seconds() - 60) < 1, f"{(deadline - started).total_seconds():.0f}s")
    r1 = E[0].put(f"/attempts/{att['id']}/answers", headers=tok, json={"attempt_question_id": qs[0]["id"], "selected_option_ids": [qs[0]["options"][0]["id"]]})
    r2 = E[0].put(f"/attempts/{att['id']}/answers", headers=tok, json={"attempt_question_id": qs[0]["id"], "selected_option_ids": [qs[0]["options"][1]["id"]]})
    check("14 answers autosave and can be changed", r1.status_code == 200 and r2.status_code == 200)
    resumed = E[0].get(f"/attempts/{att['id']}", headers=tok).json()
    saved = next(x for x in resumed["questions"] if x["id"] == qs[0]["id"])["answer"]["selected"]
    check("14 latest saved answer is what the server holds", saved == [qs[0]["options"][1]["id"]])
    # Second employee starts too, answers everything correctly-ish, submits; first one walks away (browser closed).
    s1 = E[1].post(f"/exams/{inst['id']}/start").json()
    t1 = {"X-Exam-Session": s1["session_token"]}
    for x in s1["questions"]:
        E[1].put(f"/attempts/{s1['attempt']['id']}/answers", headers=t1, json={"attempt_question_id": x["id"], "selected_option_ids": [x["options"][0]["id"]]})
    sub = E[1].post(f"/attempts/{s1['attempt']['id']}/submit", headers=t1)
    sub2 = E[1].post(f"/attempts/{s1['attempt']['id']}/submit", headers=t1)
    check("17 manual submit is idempotent", sub.status_code == 200 and sub2.status_code == 200)
    print(f"    waiting for employee 0's deadline ({(deadline - datetime.now(timezone.utc)).total_seconds():.0f}s) plus the worker…", flush=True)
    time.sleep(max(0, (deadline - datetime.now(timezone.utc)).total_seconds()) + 0.5)
    late = E[0].put(f"/attempts/{att['id']}/answers", headers=tok, json={"attempt_question_id": qs[1]["id"], "selected_option_ids": [qs[1]["options"][0]["id"]]})
    check("17 answer at/after the deadline rejected", late.status_code == 410, str(late.status_code))
    time.sleep(args.worker_wait)
    res0 = E[0].get(f"/my/results/{att['id']}")
    body0 = res0.json() if res0.status_code == 200 else {}
    check("16 attempt auto-submitted by the server with no client", body0.get("submit_reason") in ("time_expired", "window_closed"), f"reason={body0.get('submit_reason')}")
    res1 = E[1].get(f"/my/results/{s1['attempt']['id']}").json()
    check("19 objective scoring uses marks (not counts)", res1.get("max_score") == 8.0, f"max_score={res1.get('max_score')} (2+2 easy/medium×1, 2 hard×2)")
    pct_ok = res1.get("max_score") and abs(res1["percentage"] - res1["score"] / res1["max_score"] * 100) < 0.01
    check("19 percentage = marks obtained / max marks × 100", bool(pct_ok), f"{res1.get('score')}/{res1.get('max_score')} = {res1.get('percentage')}%")
    check("19 skill-wise breakdown present", bool(res1.get("skills") or res1.get("skill_breakdown") or res1.get("per_skill")), ",".join(k for k in res1 if "skill" in k))

    # ---------------------------------------------------------------- 25. persistence (read back through a fresh client)
    A2 = login(args.api, args.admin_email, admin_pw)
    det = A2.get(f"/instances/{inst['id']}").json()
    statuses = sorted({x["status"] for x in det["assignments"]})
    check("25 results persisted and readable by a new session", any(x["attempts"] for x in det["assignments"]), f"assignment statuses {statuses}")
    return report()


def report() -> int:
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    for name, _, detail in failed:
        print(f"  FAILED: {name} {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
