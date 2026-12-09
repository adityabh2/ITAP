"""Scheduling / examination-lifecycle API tests against the running gate stack (real API, real worker, real clock).

Writes sanitized evidence to docs/qa-evidence/scheduling_api_tests.{json,md} (no tokens, no passwords).

* SCH-TEST-01 waits on the wall clock for the running worker (about 10 minutes, in a background thread).
* SCH-TEST-03 checks publication/opening/closing one second before / at (+50 ms) / after on the live server clock
  (the response field ``server_now`` is recorded); exact-instant checks live in tests/test_qa_scheduling_regressions.py
  (``clock.set_now``).
* Some steps call the app's own scheduler job functions in-process against the gate DB (repeated and concurrent
  runs, recurrence previews); those rows say "in-process". In-process calls use the backend code ON DISK, the live
  API uses the code it was started with.

Usage (from backend/):  python -m scripts.qa.run_scheduling_api_tests [--api URL] [--quick]
  --quick skips the long wall-clock waits (SCH-TEST-01, series history) and records them as NOT YET RUN.
"""
from __future__ import annotations

import calendar
import hashlib
import re
import sys
import threading
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import text  # noqa: E402

from scripts.qa.qa_common import (IST, QA_DOMAIN, Api, Recorder, app_env, base_args, gate_db_url,  # noqa: E402
                                  ist_fmt, parse_ts, read_state, session_factory, sleep_until, to_ist_local, utcnow,
                                  wait_for)

ENV = "gate stack (API :8002/:8003, worker 5 s, DB itap_gate, PostgreSQL 16 via pgserver)"
ROLES_DENIED = ["employee", "department_head", "manager", "reviewer", "performance_reviewer"]


def sec(dt: datetime) -> datetime:
    """Round up to the next whole second."""
    return (dt + timedelta(seconds=1)).replace(microsecond=0)


class Ctx:
    def __init__(self, api: Api, sf, state: dict, rec: Recorder):
        self.api, self.sf, self.st, self.rec = api, sf, state, rec
        self.people = state["people"]
        self.active = sorted(p["id"] for p in self.people.values() if p["kind"] == "active")
        self.excluded = sorted(p["id"] for p in self.people.values() if p["kind"] != "active")
        self.shared: dict = {}

    # ---------------------------------------------------------------- shortcuts
    def aid(self, code: str) -> int:
        return self.st["assessments"][code]["id"]

    def email(self, local: str) -> str:
        return f"{local}@{QA_DOMAIN}"

    def uid(self, local: str) -> int:
        return self.people[local]["id"]

    def q(self, sql: str, **params) -> list:
        with self.sf() as db:
            return [tuple(r) for r in db.execute(text(sql), params)]

    def scalar(self, sql: str, **params):
        with self.sf() as db:
            return db.execute(text(sql), params).scalar()

    def once(self, code: str, opens: datetime, window: int, publish: datetime | None = None, api: Api | None = None,
             extra: dict | None = None) -> tuple[dict, dict]:
        api = api or self.api
        rule = {"once_at": to_ist_local(opens), "window_minutes": window, **(extra or {})}
        if publish is not None:
            rule["publish_at"] = to_ist_local(publish)
        s = api.post(f"/assessments/{self.aid(code)}/schedules", json={"frequency": "once", "rule": rule,
                                                                        "timezone": "Asia/Kolkata"}, expect=201).json()
        inst = [i for i in api.get("/instances", params={"assessment_id": self.aid(code)}).json()
                if i["schedule_id"] == s["id"]]
        return s, inst[0]

    def instances(self, code: str, sid: int | None = None, api: Api | None = None) -> list[dict]:
        api = api or self.api
        out = api.get("/instances", params={"assessment_id": self.aid(code)}).json()
        return [i for i in out if sid is None or i["schedule_id"] == sid]

    def my_items(self, local: str, api: Api | None = None) -> dict:
        return (api or self.api).get("/my/assessments", who=self.email(local)).json()

    def start(self, local: str, iid: int, api: Api | None = None):
        return (api or self.api).post(f"/exams/{iid}/start", who=self.email(local))

    def submit(self, local: str, st: dict, api: Api | None = None):
        return (api or self.api).post(f"/attempts/{st['attempt']['id']}/submit", who=self.email(local),
                                      headers={"X-Exam-Session": st["session_token"] or ""})

    def notifs(self, like: str) -> list:
        return self.q("SELECT user_id, title, dedupe_key, at FROM notifications WHERE dedupe_key LIKE :k ORDER BY id",
                      k=like)

    def inst_mails(self, iid: int) -> list:
        """Every e-mail job keyed to this instance (email:<kind>:<iid>:<user>...)."""
        with self.sf() as db:
            return [tuple(r) for r in db.execute(text(
                "SELECT user_id, to_email, template_code, send_after, dedupe_key, status FROM email_notification_jobs "
                "WHERE dedupe_key ~ :rx ORDER BY id"), {"rx": rf"^email:[a-z]+:{iid}:"})]

    def inst_notifs(self, iid: int) -> list:
        with self.sf() as db:
            return [tuple(r) for r in db.execute(text(
                "SELECT user_id, title, dedupe_key, at FROM notifications WHERE dedupe_key ~ :rx ORDER BY id"),
                {"rx": rf"^[a-z-]+:{iid}:"})]

    def mails(self, like: str) -> list:
        return self.q("SELECT user_id, to_email, template_code, send_after, dedupe_key, status FROM "
                      "email_notification_jobs WHERE dedupe_key LIKE :k ORDER BY id", k=like)

    def audits(self, action: str, entity_id: int) -> list:
        return self.q("SELECT action, old_values, new_values, at FROM audit_logs WHERE action=:a AND entity_id=:e "
                      "ORDER BY id", a=action, e=str(entity_id))

    def run(self, test_id: str, fn, *args):
        """Run one test function; an unexpected exception is recorded as FAIL, never stops the suite."""
        try:
            fn(self, *args)
        except Exception as exc:  # noqa: BLE001
            self.rec.add(test_id, "-", "-", "test harness", "test completes", f"{type(exc).__name__}: {exc}"[:500],
                         "FAIL", detail={"traceback": traceback.format_exc()[-3000:]})


def mail_rows(rows) -> list[dict]:
    return [{"user_id": r[0], "to": r[1], "template": r[2], "send_after": ist_fmt(r[3]), "dedupe_key": r[4],
             "status": r[5]} for r in rows]


# =============================================================================== SCH-TEST-01 (real worker)

def t01_future_publication(c: Ctx) -> None:
    api = Api(c.api.base)  # own client: runs in a thread
    T, code = "SCH-TEST-01", "SCH-02"
    now = api.server_now()
    P = sec(now + timedelta(minutes=3))
    OPN, C = P + timedelta(minutes=3), P + timedelta(minutes=6)
    s, inst = c.once(code, OPN, 3, P, api=api)
    iid = inst["id"]
    c.shared["t01_iid"] = iid
    tgt = f"{code} a#{c.aid(code)} inst#{iid}"
    c.rec.check(T + "a", tgt, "Assessment Manager (admin)", "create once schedule publish +3m / open +6m / close +9m",
                f"instance stored with publish={ist_fmt(P)} open={ist_fmt(OPN)} close={ist_fmt(C)}, lifecycle scheduled",
                parse_ts(inst["publish_at"]) == P and parse_ts(inst["opens_at"]) == OPN and parse_ts(inst["closes_at"]) == C
                and inst["lifecycle"] == "scheduled" and not inst["is_published"],
                f"publish={ist_fmt(inst['publish_at'])} open={ist_fmt(inst['opens_at'])} close="
                f"{ist_fmt(inst['closes_at'])} lifecycle={inst['lifecycle']} is_published={inst['is_published']}",
                server_time=now.isoformat(), detail=inst)
    mine = c.my_items("qa.sched1", api)
    r = c.start("qa.sched1", iid, api)
    n, m = c.notifs(f"assign:{iid}:%"), c.mails(f"email:%:{iid}:%")
    c.rec.check(T + "b", tgt, "Employee qa.sched1", "before publication: GET /my/assessments, POST start, DB queue",
                "absent from employee list, start refused, 0 notifications, 0 e-mail jobs",
                iid not in [i["instance_id"] for i in mine["items"]] and r.status_code == 403 and not n and not m,
                f"listed={iid in [i['instance_id'] for i in mine['items']]} start={r.status_code} notifications={len(n)} "
                f"email_jobs={len(m)}", server_time=mine["server_now"])
    sleep_until(P + timedelta(seconds=12), "for publication (+worker tick)")
    pub_at = c.scalar("SELECT published_at FROM assessment_instances WHERE id=:i", i=iid)
    mine = c.my_items("qa.sched1", api)
    item = next((i for i in mine["items"] if i["instance_id"] == iid), None)
    r = c.start("qa.sched1", iid, api)
    n = c.notifs(f"assign:{iid}:%")
    m = c.mails(f"email:assign:{iid}:%")
    rem = c.mails(f"email:remind:{iid}:%")
    n_users = sorted(x[0] for x in n)
    m_users = sorted(x[0] for x in m)
    lat = (pub_at - P).total_seconds() if pub_at else None
    c.rec.check(T + "c", tgt, "worker + Employee qa.sched1", "after publish time: DB published_at, list, start",
                "published_at stamped by worker, visible (phase upcoming), start refused 409 (not open yet)",
                pub_at is not None and item is not None and item["phase"] == "upcoming" and r.status_code == 409,
                f"published_at={ist_fmt(pub_at)} (worker latency {lat}s) phase={item and item['phase']} "
                f"start={r.status_code} {r.json().get('detail') if r.status_code != 200 else ''}",
                server_time=mine["server_now"])
    c.rec.check(T + "d", tgt, "worker", "publication notifications + e-mail jobs per target",
                f"1 in-app notification + 1 'assessment_published' e-mail job for each of the {len(c.active)} active "
                f"QA targets; none for deactivated/pending users; reminder job at open-2m",
                n_users == c.active and m_users == c.active and all(x[2] == "assessment_published" for x in m)
                and len(rem) == len(c.active) and all(x[3] == OPN - timedelta(minutes=2) for x in rem),
                f"notifications users={n_users} email users={m_users} templates={sorted({x[2] for x in m})} "
                f"reminders={len(rem)} at {sorted({ist_fmt(x[3]) for x in rem})}",
                detail={"notifications": [list(map(str, x)) for x in n], "emails": mail_rows(m + rem)})
    sleep_until(OPN + timedelta(seconds=2), "for opening")
    r = c.start("qa.sched1", iid, api)
    ok = r.status_code == 200
    st = r.json() if ok else {}
    if ok:
        c.submit("qa.sched1", st, api)
    c.rec.check(T + "e", tgt, "Employee qa.sched1", "after opening: POST start",
                "start allowed; deadline = closes_at (window shorter than duration)",
                ok and parse_ts(st["attempt"]["deadline_at"]) == C and st["attempt"]["deadline_reason"] == "window_close",
                f"start={r.status_code} deadline={st.get('attempt', {}).get('deadline_at')} "
                f"reason={st.get('attempt', {}).get('deadline_reason')}",
                server_time=st.get("attempt", {}).get("server_now"))
    sleep_until(C + timedelta(seconds=2), "for closing")
    r = c.start("qa.sched2", iid, api)
    closed = wait_for(lambda: c.scalar("SELECT status FROM assessment_instances WHERE id=:i", i=iid) == "closed", 40, 2)
    missed = c.q("SELECT user_id, status FROM assessment_assignments WHERE instance_id=:i ORDER BY user_id", i=iid)
    c.rec.check(T + "f", tgt, "Employee qa.sched2 + worker", "after close: POST start; worker close job",
                "start refused 409 (closed); worker marks instance closed, non-starters missed, starter completed",
                r.status_code == 409 and closed and all(s_ == ("completed" if u == c.uid("qa.sched1") else "missed")
                                                        for u, s_ in missed),
                f"start={r.status_code} instance closed={bool(closed)} assignments={missed}",
                server_time=api.server_now().isoformat())


# =============================================================================== SCH-TEST-02

def t02_publish_after_open(c: Ctx) -> None:
    T, code = "SCH-TEST-02", "SCH-07"
    aid = c.aid(code)
    now = c.api.server_now()
    OPN = sec(now + timedelta(hours=2))
    before = len(c.instances(code))
    nb = c.scalar("SELECT count(*) FROM assessment_schedules WHERE assessment_id=:a", a=aid)
    bad = {"frequency": "once", "rule": {"once_at": to_ist_local(OPN), "publish_at": to_ist_local(OPN + timedelta(minutes=1)),
                                         "window_minutes": 60}, "timezone": "Asia/Kolkata"}
    r = c.api.post(f"/assessments/{aid}/schedules", json=bad)
    after = len(c.instances(code))
    na = c.scalar("SELECT count(*) FROM assessment_schedules WHERE assessment_id=:a", a=aid)
    c.rec.check(T + "a", f"{code} a#{aid}", "Assessment Manager (admin)", "POST schedule publish_at = open + 1 min",
                "422; no schedule, no instance (so no notification / e-mail can exist)",
                r.status_code == 422 and before == after and nb == na,
                f"HTTP {r.status_code} '{r.json().get('detail')}' instances {before}->{after} schedules {nb}->{na}")
    s, inst = c.once(code, OPN, 60, OPN - timedelta(hours=1))
    iid = inst["id"]
    snap = lambda: c.q("SELECT opens_at, closes_at, publish_at, status FROM assessment_instances WHERE id=:i", i=iid)  # noqa: E731
    keys = lambda: (len(c.notifs(f"%:{iid}:%")), len(c.mails(f"%:{iid}:%")))  # noqa: E731
    s0, k0, n0 = snap(), keys(), len(c.instances(code))
    r = c.api.put(f"/schedules/{s['id']}", json=bad)
    rule_now = c.scalar("SELECT rule FROM assessment_schedules WHERE id=:s", s=s["id"])
    c.rec.check(T + "b", f"{code} sched#{s['id']} inst#{iid}", "Assessment Manager (admin)",
                "PUT schedule with publish_at after once_at", "422; schedule rule, instance, notifications unchanged",
                r.status_code == 422 and snap() == s0 and keys() == k0 and len(c.instances(code)) == n0
                and rule_now.get("publish_at") == to_ist_local(OPN - timedelta(hours=1)),
                f"HTTP {r.status_code}; instance unchanged={snap() == s0}; notif/email keys {k0}->{keys()}")
    a0 = len(c.audits("instance.reschedule", iid))
    r = c.api.post(f"/instances/{iid}/reschedule", json={
        "opens_at": (OPN + timedelta(hours=1)).isoformat(), "closes_at": (OPN + timedelta(hours=2)).isoformat(),
        "publish_at": (OPN + timedelta(hours=1, minutes=30)).isoformat()})
    c.rec.check(T + "c", f"{code} inst#{iid}", "Assessment Manager (admin)",
                "POST reschedule publish_at 30 min after the new opening",
                "422; instance, audit, notifications and e-mail jobs unchanged",
                r.status_code == 422 and snap() == s0 and keys() == k0 and len(c.audits("instance.reschedule", iid)) == a0,
                f"HTTP {r.status_code} '{r.json().get('detail')}'; unchanged={snap() == s0}; keys {k0}->{keys()}")
    c.shared["sch07_unpublished"] = iid


# =============================================================================== SCH-TEST-03 (live boundaries)

def t03_boundaries(c: Ctx) -> None:
    T, code = "SCH-TEST-03", "SCH-13"
    now = c.api.server_now()
    P = sec(now + timedelta(seconds=40))
    OPN, C = P + timedelta(seconds=15), P + timedelta(seconds=75)
    s, inst = c.once(code, OPN, 1, P)
    iid = inst["id"]
    c.shared["t03_iid"] = iid
    tgt = f"{code} inst#{iid}"
    listed = lambda: c.my_items("qa.sched3")  # noqa: E731
    for label, t, expect in (("P-1s", P - timedelta(seconds=1), False), ("P+50ms", P + timedelta(milliseconds=50), True),
                             ("P+1s", P + timedelta(seconds=1), True)):
        sleep_until(t)
        mine = listed()
        got = iid in [i["instance_id"] for i in mine["items"]]
        c.rec.check(T + f" publish {label}", tgt, "Employee qa.sched3", f"GET /my/assessments at {label} (publish "
                    f"{ist_fmt(P)})", "visible" if expect else "not visible", got == expect,
                    f"visible={got} server_now={mine['server_now']}", server_time=mine["server_now"])
    plan = [("open O-1s", OPN - timedelta(seconds=1), "qa.sched3", 409), ("open O+50ms", OPN + timedelta(milliseconds=50),
                                                                          "qa.sched3", 200),
            ("open O+1s", OPN + timedelta(seconds=1), "qa.sched4", 200), ("close C-1s", C - timedelta(seconds=1), "qa.sched5", 200),
            ("close C+50ms", C + timedelta(milliseconds=50), "qa.sched1", 409), ("close C+1s", C + timedelta(seconds=1),
                                                                               "qa.sched2", 409)]
    for label, t, who, exp in plan:
        sleep_until(t)
        r = c.start(who, iid)
        body = r.json()
        st_time = body.get("attempt", {}).get("server_now") if r.status_code == 200 else c.api.server_now().isoformat()
        extra = ""
        ok = r.status_code == exp
        if r.status_code == 200:
            extra = f" deadline={body['attempt']['deadline_at']} reason={body['attempt']['deadline_reason']}"
            if label.startswith("close"):
                ok = ok and parse_ts(body["attempt"]["deadline_at"]) == C
            c.submit(who, body)
        c.rec.check(T + f" {label}", tgt, f"Employee {who}", f"POST start at {label} (open {ist_fmt(OPN)}, close "
                    f"{ist_fmt(C)})", f"HTTP {exp}", ok, f"HTTP {r.status_code} {body.get('detail', '')}{extra}",
                    server_time=st_time)
    c.rec.add(T + " exact instants", tgt, "-", "pytest with clock.set_now: tests/test_qa_scheduling_regressions.py::"
              "test_exact_second_boundaries", "refused 1 s before, allowed at, allowed 1 s after (publish/open); allowed"
              " 1 s before close, refused at and after", "see pytest summary in SCHEDULING_TEST_REPORT.md",
              "PASS" if c.shared.get("pytest_boundaries") else "NOT YET RUN")


# =============================================================================== deadline rule

def t04_deadline(c: Ctx) -> None:
    T = "SCH-TEST-04"
    now = c.api.server_now()
    s, inst = c.once("SCH-14", now - timedelta(minutes=1), 10)
    r = c.start("qa.sched1", inst["id"])
    st = r.json()
    c.rec.check(T + " window-first", f"SCH-14 inst#{inst['id']}", "Employee qa.sched1",
                "30-min exam in a 10-min window opened 1 min ago: POST start",
                "deadline = closes_at (reason window_close)",
                r.status_code == 200 and parse_ts(st["attempt"]["deadline_at"]) == parse_ts(inst["closes_at"])
                and st["attempt"]["deadline_reason"] == "window_close",
                f"HTTP {r.status_code} deadline={st.get('attempt', {}).get('deadline_at')} closes={inst['closes_at']} "
                f"reason={st.get('attempt', {}).get('deadline_reason')}", server_time=st.get("attempt", {}).get("server_now"))
    if r.status_code == 200:
        c.submit("qa.sched1", st)
    c.shared["sch14_iid"] = inst["id"]
    s, inst2 = c.once("SCH-13", now - timedelta(minutes=1), 60)
    r = c.start("qa.sched1", inst2["id"])
    st = r.json()
    exp = parse_ts(st["attempt"]["started_at"]) + timedelta(minutes=2) if r.status_code == 200 else None
    c.rec.check(T + " duration-first", f"SCH-13 inst#{inst2['id']}", "Employee qa.sched1",
                "2-min exam in a 60-min window: POST start", "deadline = started_at + 2 min (reason duration)",
                r.status_code == 200 and parse_ts(st["attempt"]["deadline_at"]) == exp
                and st["attempt"]["deadline_reason"] == "duration",
                f"HTTP {r.status_code} started={st.get('attempt', {}).get('started_at')} deadline="
                f"{st.get('attempt', {}).get('deadline_at')} reason={st.get('attempt', {}).get('deadline_reason')}",
                server_time=st.get("attempt", {}).get("server_now"))
    if r.status_code == 200:
        c.submit("qa.sched1", st)
    c.shared["sch13_running_iid"] = inst2["id"]


# =============================================================================== recurrence

def _ist_today(c: Ctx) -> date:
    return c.api.server_now().astimezone(IST).date()


def _check_series(c: Ctx, T: str, code: str, sched: dict, exp_dates: list[date], hhmm: str, window: int,
                  lead: int | None) -> list[dict]:
    insts = sorted(c.instances(code, sched["id"]), key=lambda i: i["opens_at"])
    got = [parse_ts(i["opens_at"]).astimezone(IST).date() for i in insts]
    hh, mm = map(int, hhmm.split(":"))
    times_ok = all(parse_ts(i["opens_at"]).astimezone(IST).strftime("%H:%M") == hhmm
                   and parse_ts(i["closes_at"]) - parse_ts(i["opens_at"]) == timedelta(minutes=window) for i in insts)
    pub_ok = all(parse_ts(i["publish_at"]) <= parse_ts(i["opens_at"]) for i in insts)
    if lead is not None:
        created = parse_ts(sched.get("created_at")) or c.api.server_now()
        pub_ok = pub_ok and all(abs((parse_ts(i["publish_at"]) - max(parse_ts(i["opens_at"]) - timedelta(minutes=lead),
                                                                      created)).total_seconds()) < 120 for i in insts)
    assigned_ok = all(i["assigned"] == len(c.active) for i in insts)
    nots = {i["id"]: len(c.notifs(f"assign:{i['id']}:%")) for i in insts}
    notif_ok = all(nots[i["id"]] == (len(c.active) if i["is_published"] else 0) for i in insts)
    rows = [{"instance": i["id"], "key": i["occurrence_key"], "publish": ist_fmt(i["publish_at"]),
             "open": ist_fmt(i["opens_at"]), "close": ist_fmt(i["closes_at"]), "assigned": i["assigned"],
             "published": i["is_published"], "notifications": nots[i["id"]]} for i in insts]
    c.rec.check(T, f"{code} sched#{sched['id']}", "Assessment Manager (admin)",
                f"create {sched['frequency']} schedule {sched['rule']}",
                f"instances on {[d.isoformat() for d in exp_dates]} at {hhmm} IST, window {window} min, publish<=open"
                + (f" (= open-{lead} min, not before creation)" if lead is not None else "")
                + f", {len(c.active)} assignments each, notifications only for published ones",
                got == exp_dates and times_ok and pub_ok and assigned_ok and notif_ok,
                f"dates={[d.isoformat() for d in got]} times_ok={times_ok} publish_ok={pub_ok} assigned_ok={assigned_ok}"
                f" notifications_ok={notif_ok}", detail=rows)
    return insts


def t05_recurrence(c: Ctx) -> None:
    D = _ist_today(c)
    now = c.api.server_now()
    horizon = (now + timedelta(days=21)).astimezone(IST).date()
    # daily
    rule = {"start_date": (D + timedelta(days=1)).isoformat(), "end_date": (D + timedelta(days=5)).isoformat(),
            "times": ["10:00"], "window_minutes": 60, "publish_lead_minutes": 1440}
    s = c.api.post(f"/assessments/{c.aid('SCH-03')}/schedules", json={"frequency": "daily", "rule": rule,
                                                                      "timezone": "Asia/Kolkata"}, expect=201).json()
    c.shared["daily_sched"] = s
    c.shared["daily"] = _check_series(c, "REC-DAILY", "SCH-03", s, [D + timedelta(days=k) for k in range(1, 6)],
                                      "10:00", 60, 1440)
    # weekly, Wednesday
    rule = {"start_date": D.isoformat(), "end_date": (D + timedelta(days=20)).isoformat(), "weekdays": [2],
            "times": ["09:30"], "window_minutes": 60}
    s = c.api.post(f"/assessments/{c.aid('SCH-04')}/schedules", json={"frequency": "weekly", "rule": rule,
                                                                      "timezone": "Asia/Kolkata"}, expect=201).json()
    exp = [D + timedelta(days=k) for k in range(0, 21) if (D + timedelta(days=k)).weekday() == 2
           and datetime(*(D + timedelta(days=k)).timetuple()[:3], 10, 30, tzinfo=IST) > now]
    _check_series(c, "REC-WEEKLY", "SCH-04", s, exp, "09:30", 60, None)
    # monthly (live: only dates inside the 21-day generation horizon exist yet)
    rule = {"start_date": D.isoformat(), "month_days": [5, 31], "times": ["11:00"], "window_minutes": 60}
    s = c.api.post(f"/assessments/{c.aid('SCH-05')}/schedules", json={"frequency": "monthly", "rule": rule,
                                                                      "timezone": "Asia/Kolkata"}, expect=201).json()
    exp = [D + timedelta(days=k) for k in range(0, (horizon - D).days + 1) if (D + timedelta(days=k)).day in (5, 31)
           and datetime(*(D + timedelta(days=k)).timetuple()[:3], 12, 0, tzinfo=IST) > now]
    _check_series(c, "REC-MONTHLY live", "SCH-05", s, exp, "11:00", 60, None)
    # custom interval with end date; max_occurrences (occurrence limit)
    rule = {"start_date": (D + timedelta(days=1)).isoformat(), "end_date": (D + timedelta(days=10)).isoformat(),
            "interval_days": 3, "times": ["14:00"], "window_minutes": 60}
    s = c.api.post(f"/assessments/{c.aid('SCH-06')}/schedules", json={"frequency": "custom", "rule": rule,
                                                                      "timezone": "Asia/Kolkata"}, expect=201).json()
    _check_series(c, "REC-CUSTOM end_date", "SCH-06", s, [D + timedelta(days=k) for k in (1, 4, 7, 10)], "14:00", 60, None)
    rule2 = {"start_date": (D + timedelta(days=2)).isoformat(), "interval_days": 2, "times": ["15:00"],
             "window_minutes": 30, "max_occurrences": 3}
    r = c.api.post(f"/assessments/{c.aid('SCH-06')}/schedules", json={"frequency": "custom", "rule": rule2,
                                                                      "timezone": "Asia/Kolkata"})
    if r.status_code == 201:
        got = len(c.instances("SCH-06", r.json()["id"]))
        c.rec.check("REC-CUSTOM occurrence limit", f"SCH-06 sched#{r.json()['id']}", "Assessment Manager (admin)",
                    f"custom every 2 days, no end date, max_occurrences 3: {rule2}",
                    "exactly 3 instances (limit honoured)", got == 3, f"{got} instances generated in the 21-day horizon")
    else:
        c.rec.check("REC-CUSTOM occurrence limit", "SCH-06", "Assessment Manager (admin)", f"rule {rule2}",
                    "limit accepted and honoured", False, f"HTTP {r.status_code} {r.text[:200]}")


def t05_monthly_preview(c: Ctx) -> None:
    """In-process: the app's own schedule_windows() over Dec 2026 - May 2027 for month days 28-31 and -1."""
    from zoneinfo import ZoneInfo

    from app.models import AssessmentSchedule
    from app.services.scheduler import schedule_windows
    start, end = datetime(2026, 12, 1, tzinfo=IST), datetime(2027, 5, 31, 23, 59, tzinfo=IST)
    table, ok_all = {}, True
    for md in (28, 29, 30, 31, -1):
        sch = AssessmentSchedule(frequency="monthly", timezone="Asia/Kolkata",
                                 rule={"start_date": "2026-12-01", "month_days": [md], "times": ["10:00"],
                                       "window_minutes": 60})
        got = [o.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat() for _, o, _ in schedule_windows(
            sch, start.astimezone(ZoneInfo("UTC")), end.astimezone(ZoneInfo("UTC")))]
        exp = []
        for y, m in ((2026, 12), (2027, 1), (2027, 2), (2027, 3), (2027, 4), (2027, 5)):
            last = calendar.monthrange(y, m)[1]
            if md == -1:
                exp.append(date(y, m, last).isoformat())
            elif md <= last:
                exp.append(date(y, m, md).isoformat())
        table[str(md)] = got
        ok_all = ok_all and got == exp
    c.rec.check("REC-MONTHLY 28-31 preview", "scheduler.schedule_windows (in-process)", "-",
                "monthly month_days 28/29/30/31/-1, Dec 2026 - May 2027, 10:00 IST",
                "a day missing in a month is SKIPPED (no roll-over); -1 = last day of every month",
                ok_all, "; ".join(f"{k}: {v}" for k, v in table.items()), detail=table)


def t05_idempotency(c: Ctx) -> None:
    """In-process: run the scheduler job repeatedly and concurrently (2 threads, separate sessions)."""
    from app.models import AssessmentSchedule
    from app.services import scheduler
    D = _ist_today(c)
    with c.sf() as db:  # QA-only helper: a schedule row that has not been generated yet
        s = AssessmentSchedule(assessment_id=c.aid("SCH-04"), frequency="custom", timezone="Asia/Kolkata",
                               rule={"start_date": (D + timedelta(days=1)).isoformat(),
                                     "end_date": (D + timedelta(days=9)).isoformat(), "interval_days": 2,
                                     "times": ["16:00"], "window_minutes": 45}, is_active=True)
        db.add(s)
        db.commit()
        sid = s.id
    errors, results = [], []

    def worker(fn_name: str):
        try:
            with c.sf() as db:
                sch = db.get(AssessmentSchedule, sid)
                if fn_name == "generate":
                    results.append(scheduler.generate_for_schedule(db, sch))
                else:
                    results.append(scheduler.run_scheduler(db))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{fn_name}: {type(exc).__name__}: {str(exc).splitlines()[0][:160]}")

    for rnd in range(3):
        ths = [threading.Thread(target=worker, args=("generate" if rnd == 0 else "run",)) for _ in range(2)]
        [t.start() for t in ths]
        [t.join() for t in ths]
    for _ in range(3):
        worker("generate")
    dup_inst = c.q("SELECT schedule_id, occurrence_key, count(*) FROM assessment_instances WHERE schedule_id IN "
                   "(SELECT id FROM assessment_schedules WHERE assessment_id IN (SELECT id FROM assessments WHERE name "
                   "LIKE 'QA-%')) GROUP BY 1,2 HAVING count(*)>1")
    n_inst = c.scalar("SELECT count(*) FROM assessment_instances WHERE schedule_id=:s", s=sid)
    dup_asg = c.q("SELECT instance_id, user_id, count(*) FROM assessment_assignments GROUP BY 1,2 HAVING count(*)>1")
    dup_n = c.q("SELECT dedupe_key, count(*) FROM notifications WHERE dedupe_key IS NOT NULL GROUP BY 1 HAVING count(*)>1")
    dup_m = c.q("SELECT dedupe_key, count(*) FROM email_notification_jobs GROUP BY 1 HAVING count(*)>1")
    c.rec.check("REC-IDEMPOTENT concurrent", f"SCH-04 sched#{sid}", "worker job (in-process, 2 threads x 3 rounds + 3 "
                "sequential)", "generate_for_schedule / run_scheduler concurrently against the gate DB",
                "5 instances (D+1,3,5,7,9), no duplicate instances / assignments / notifications / e-mail jobs",
                n_inst == 5 and not dup_inst and not dup_asg and not dup_n and not dup_m,
                f"instances={n_inst} dup_instances={len(dup_inst)} dup_assignments={len(dup_asg)} "
                f"dup_notifications={len(dup_n)} dup_emails={len(dup_m)} results={results} "
                f"thread_errors={errors or 'none'}", detail={"errors": errors, "results": results})
    c.shared["concurrency_errors"] = errors


# =============================================================================== reschedule

def t06_reschedule(c: Ctx) -> None:
    T, code = "RESCHED", "SCH-07"
    now = c.api.server_now()
    # (a) before publication
    OPN = sec(now + timedelta(hours=3))
    s, inst = c.once(code, OPN, 60, OPN - timedelta(hours=1))
    iid = inst["id"]
    body = {"opens_at": (OPN + timedelta(hours=1)).isoformat(), "closes_at": (OPN + timedelta(hours=2)).isoformat(),
            "publish_at": (OPN + timedelta(minutes=30)).isoformat()}
    r = c.api.post(f"/instances/{iid}/reschedule", json=body)
    out = r.json()
    aud = c.audits("instance.reschedule", iid)
    vis = iid in [i["instance_id"] for i in c.my_items("qa.sched1")["items"]]
    c.rec.check(T + "-a before publication", f"{code} inst#{iid}", "Assessment Manager (admin)",
                "reschedule open +1h, publish +30m (still in future)",
                "200; new times stored; still unpublished/invisible; audit old->new; no employee notification",
                r.status_code == 200 and parse_ts(out["opens_at"]) == OPN + timedelta(hours=1) and not out["is_published"]
                and not vis and len(aud) == 1 and not c.notifs(f"resched:{iid}:%"),
                f"HTTP {r.status_code} open={ist_fmt(out.get('opens_at'))} publish={ist_fmt(out.get('publish_at'))} "
                f"visible={vis} audit_rows={len(aud)} notifications={len(c.notifs(f'resched:{iid}:%'))}",
                detail={"audit": [list(map(str, a)) for a in aud]})
    c.shared["sch07_unpublished"] = iid
    # (b) after publication, before opening, reminders queued
    OPN = sec(now + timedelta(hours=2))
    s, inst = c.once(code, OPN, 60)
    iid = inst["id"]
    old_rem = c.mails(f"email:remind:{iid}:%")
    newO = OPN + timedelta(hours=3)
    r = c.api.post(f"/instances/{iid}/reschedule", json={"opens_at": newO.isoformat(),
                                                          "closes_at": (newO + timedelta(hours=1)).isoformat()})
    item = next((i for i in c.my_items("qa.sched1")["items"] if i["instance_id"] == iid), {})
    aud = c.audits("instance.reschedule", iid)
    n = c.notifs(f"resched:{iid}:%")
    rem = c.mails(f"email:remind:{iid}:%")
    stale = [x for x in rem if x[5] == "queued" and x[3] in (OPN - timedelta(minutes=60), OPN - timedelta(minutes=30))]
    fresh = [x for x in rem if x[5] == "queued" and x[3] in (newO - timedelta(minutes=60), newO - timedelta(minutes=30))]
    c.rec.check(T + "-b published: visible+audit+notify", f"{code} inst#{iid}", "Assessment Manager / Employee",
                "publish now, open +2h (reminders 60/30 queued), reschedule open +5h",
                "employee sees new opening; audit old/new; 'rescheduled' notification per assignee",
                r.status_code == 200 and parse_ts(item.get("opens_at")) == newO and len(aud) == 1
                and sorted(x[0] for x in n) == c.active,
                f"HTTP {r.status_code} employee opens_at={ist_fmt(item.get('opens_at'))} audit={len(aud)} "
                f"notified={sorted(x[0] for x in n)}", detail={"audit": [list(map(str, a)) for a in aud]})
    c.rec.check(T + "-b reminders replaced", f"{code} inst#{iid}", "worker queue",
                "reminder e-mail jobs after the reschedule",
                f"old reminders ({len(old_rem)}) cancelled; {2 * len(c.active)} new reminders at new open-60/-30",
                not stale and len(fresh) == 2 * len(c.active),
                f"still-queued OLD reminders={len(stale)}, reminders at NEW times={len(fresh)}",
                detail=mail_rows(rem))
    c.shared["sch07_published"] = iid
    # (c) single occurrence of a series
    daily = c.shared.get("daily") or []
    if len(daily) >= 3:
        target = daily[2]
        sib_before = {i["id"]: (i["opens_at"], i["status"]) for i in daily if i["id"] != target["id"]}
        o = parse_ts(target["opens_at"]) + timedelta(hours=2)
        r = c.api.post(f"/instances/{target['id']}/reschedule", json={"opens_at": o.isoformat(),
                                                                       "closes_at": (o + timedelta(hours=1)).isoformat()})
        _run_generate_inprocess(c, c.shared["daily_sched"]["id"])
        after = {i["id"]: i for i in c.instances("SCH-03", c.shared["daily_sched"]["id"])}
        sib_after = {k: (v["opens_at"], v["status"]) for k, v in after.items() if k != target["id"]}
        c.rec.check(T + "-c single occurrence", f"SCH-03 inst#{target['id']}", "Assessment Manager (admin)",
                    "reschedule one occurrence +2h, then run the scheduler (in-process) again",
                    "only that occurrence moves; siblings unchanged; scheduler does not revert or duplicate it",
                    r.status_code == 200 and parse_ts(after[target["id"]]["opens_at"]) == o and sib_after == sib_before,
                    f"HTTP {r.status_code} moved_to={ist_fmt(after[target['id']]['opens_at'])} "
                    f"siblings_unchanged={sib_after == sib_before} count={len(after)}")
    # (e) attempts present
    iid14 = c.shared.get("sch14_iid")
    if iid14:
        att0 = c.q("SELECT id, status, deadline_at FROM attempts WHERE instance_id=:i", i=iid14)
        o = now + timedelta(hours=1)
        r = c.api.post(f"/instances/{iid14}/reschedule", json={"opens_at": o.isoformat(),
                                                                "closes_at": (o + timedelta(hours=1)).isoformat()})
        c.rec.check(T + "-e with attempts", f"SCH-14 inst#{iid14}", "Assessment Manager (admin)",
                    "reschedule a session that already has an attempt", "409; attempt untouched",
                    r.status_code == 409 and c.q("SELECT id, status, deadline_at FROM attempts WHERE instance_id=:i",
                                                 i=iid14) == att0,
                    f"HTTP {r.status_code} '{r.json().get('detail')}' attempts unchanged")
    # (f) running session without attempts
    s, inst = c.once("SCH-13", now - timedelta(minutes=1), 30)
    o = now + timedelta(hours=1)
    r = c.api.post(f"/instances/{inst['id']}/reschedule", json={"opens_at": o.isoformat(),
                                                                 "closes_at": (o + timedelta(hours=1)).isoformat()})
    c.rec.add(T + "-f running, no attempts", f"SCH-13 inst#{inst['id']}", "Assessment Manager (admin)",
              "reschedule a session that is open now but nobody started",
              "explicit rule (service.reschedule_instance): allowed while no attempt exists",
              f"HTTP {r.status_code}", "PASS" if r.status_code == 200 else "FAIL")


def _run_generate_inprocess(c: Ctx, sid: int) -> int:
    from app.models import AssessmentSchedule
    from app.services import scheduler
    with c.sf() as db:
        return scheduler.generate_for_schedule(db, db.get(AssessmentSchedule, sid))


def t06_reschedule_closed_and_cancelled(c: Ctx) -> None:
    T = "RESCHED"
    iid = c.shared.get("t03_iid")
    if iid:
        wait_for(lambda: c.scalar("SELECT status FROM assessment_instances WHERE id=:i", i=iid) == "closed", 60, 2)
        before = c.q("SELECT status, opens_at, closes_at FROM assessment_instances WHERE id=:i", i=iid)
        now = c.api.server_now()
        r = c.api.post(f"/instances/{iid}/reschedule", json={"opens_at": (now - timedelta(minutes=1)).isoformat(),
                                                              "closes_at": (now + timedelta(minutes=30)).isoformat()})
        reopened = ""
        if r.status_code == 200:
            r2 = c.start("qa.sched1", iid)
            reopened = f"; afterwards qa.sched1 (marked missed) start -> HTTP {r2.status_code}"
            if r2.status_code == 200:
                c.submit("qa.sched1", r2.json())
        c.rec.check(T + "-g closed session", f"SCH-13 inst#{iid}", "Assessment Manager (admin)",
                    f"reschedule a CLOSED session (status {before[0][0]}) into an open window",
                    "409: a completed session is history and cannot be reopened",
                    r.status_code == 409, f"HTTP {r.status_code}{reopened}")
    iid = c.shared.get("cancelled_published")
    if iid:
        o = c.api.server_now() + timedelta(hours=2)
        r = c.api.post(f"/instances/{iid}/reschedule", json={"opens_at": o.isoformat(),
                                                              "closes_at": (o + timedelta(hours=1)).isoformat()})
        c.rec.check(T + "-h cancelled session", f"SCH-08 inst#{iid}", "Assessment Manager (admin)",
                    "reschedule a CANCELLED session", "409: cancelled sessions cannot be rescheduled",
                    r.status_code == 409, f"HTTP {r.status_code}")


# =============================================================================== cancellation

def t07_cancel(c: Ctx) -> None:
    T, code = "CANCEL", "SCH-08"
    now = c.api.server_now()
    OPN = sec(now + timedelta(hours=3))
    s, inst = c.once(code, OPN, 60, OPN - timedelta(hours=1))
    iid = inst["id"]
    r = c.api.post(f"/instances/{iid}/cancel")
    c.rec.check(T + "-a future unpublished", f"{code} inst#{iid}", "Assessment Manager (admin)", "cancel",
                "200 lifecycle cancelled; no notification (nobody was told); audit row",
                r.status_code == 200 and r.json()["lifecycle"] == "cancelled" and not c.notifs(f"cancel:{iid}:%")
                and len(c.audits("instance.cancel", iid)) == 1,
                f"HTTP {r.status_code} lifecycle={r.json().get('lifecycle')} notifications="
                f"{len(c.notifs(f'cancel:{iid}:%'))} audit={len(c.audits('instance.cancel', iid))}")
    c.shared["cancelled_unpublished"] = iid
    OPN = sec(now + timedelta(hours=2))
    s, inst = c.once(code, OPN, 60)
    iid = inst["id"]
    r = c.api.post(f"/instances/{iid}/cancel")
    item = next((i for i in c.my_items("qa.sched1")["items"] if i["instance_id"] == iid), {})
    rs = c.start("qa.sched1", iid)
    n = c.notifs(f"cancel:{iid}:%")
    m = c.mails(f"%:{iid}:%")
    queued = [x for x in m if x[5] == "queued" and x[2] == "assessment_reminder"]
    cancelled_mail = [x for x in m if x[2] == "assessment_cancelled"]
    c.rec.check(T + "-b published unopened", f"{code} inst#{iid}", "Assessment Manager / Employee qa.sched1",
                "publish now (open +2h), cancel; employee list + start", "employee sees phase cancelled; start refused; "
                "cancellation notification per assignee; audit",
                r.status_code == 200 and item.get("phase") == "cancelled" and rs.status_code in (403, 409)
                and sorted(x[0] for x in n) == c.active and len(c.audits("instance.cancel", iid)) == 1,
                f"HTTP {r.status_code} phase={item.get('phase')} start={rs.status_code} '{rs.json().get('detail')}' "
                f"notified={sorted(x[0] for x in n)}")
    c.rec.check(T + "-b start answer (D-023)", f"{code} inst#{iid}", "Employee qa.sched1",
                "POST start on a cancelled, published session", "409 'This session was cancelled' (session_cancelled)",
                rs.status_code == 409 and rs.json().get("code") == "session_cancelled",
                f"HTTP {rs.status_code} {rs.json()}")
    c.rec.check(T + "-b e-mail queue", f"{code} inst#{iid}", "worker queue", "pending reminder e-mails after cancel",
                "no reminder left queued for a cancelled session; one 'assessment_cancelled' e-mail per assignee",
                not queued and len(cancelled_mail) == len(c.active),
                f"reminders still queued={len(queued)} cancellation e-mails={len(cancelled_mail)}", detail=mail_rows(m))
    c.shared["cancelled_published"] = iid
    # unauthorized roles
    target = c.shared.get("sch07_unpublished")
    for role in ROLES_DENIED:
        o = now + timedelta(hours=5)
        res = [c.api.post(f"/instances/{target}/cancel", who=role).status_code,
               c.api.post(f"/instances/{target}/reschedule", who=role,
                          json={"opens_at": o.isoformat(), "closes_at": (o + timedelta(hours=1)).isoformat()}).status_code,
               c.api.post(f"/assessments/{c.aid('SCH-01')}/schedules", who=role,
                          json={"frequency": "once", "rule": {"once_at": to_ist_local(o), "window_minutes": 30}}).status_code,
               c.api.post(f"/instances/{target}/publish-now", who=role).status_code]
        c.rec.check(T + f"-e unauthorized {role}", f"SCH-07 inst#{target}", role,
                    "cancel / reschedule / create schedule / publish-now", "403 for every call",
                    all(x == 403 for x in res), f"HTTP {res}")
    still = c.scalar("SELECT status FROM assessment_instances WHERE id=:i", i=target)
    c.rec.check(T + "-e target untouched", f"SCH-07 inst#{target}", "-", "instance status after refused calls",
                "still scheduled", still == "scheduled", f"status={still}")


def t07_cancel_persists(c: Ctx) -> None:
    """Run at the end (several worker run_schedules ticks later): cancelled future sessions must stay cancelled."""
    for key in ("cancelled_unpublished", "cancelled_published"):
        iid = c.shared.get(key)
        if not iid:
            continue
        st = c.scalar("SELECT status FROM assessment_instances WHERE id=:i", i=iid)
        asg = sorted({x[0] for x in c.q("SELECT status FROM assessment_assignments WHERE instance_id=:i", i=iid)})
        c.rec.check(f"CANCEL-g {key} persists", f"SCH-08 inst#{iid}", "live worker (run_schedules every 60 s)",
                    "re-read a cancelled future one-off session at the end of the run",
                    "still cancelled (worker must not regenerate it)", st == "cancelled" and asg == ["cancelled"],
                    f"instance status={st}, assignment statuses={asg}")


def t07_cancel_completed(c: Ctx, iid: int) -> None:
    before = c.q("SELECT user_id, status FROM assessment_assignments WHERE instance_id=:i ORDER BY user_id", i=iid)
    r = c.api.post(f"/instances/{iid}/cancel")
    after = c.q("SELECT user_id, status FROM assessment_assignments WHERE instance_id=:i ORDER BY user_id", i=iid)
    c.rec.check("CANCEL-f completed session", f"SCH-02 inst#{iid}", "Assessment Manager (admin)",
                "cancel a CLOSED (completed) session", "409; completed history (assignments missed/completed) unchanged",
                r.status_code == 409 and before == after, f"HTTP {r.status_code}; assignments before={before} after={after}")


# =============================================================================== series history / pause / revival

def t_series(c: Ctx) -> None:
    api = Api(c.api.base)
    now = api.server_now()
    first = (now + timedelta(minutes=2)).astimezone(IST)
    hhmm = first.strftime("%H:%M")
    D = first.date()
    rule = {"start_date": D.isoformat(), "end_date": (D + timedelta(days=3)).isoformat(), "times": [hhmm],
            "window_minutes": 1}
    s = api.post(f"/assessments/{c.aid('SCH-06')}/schedules", json={"frequency": "daily", "rule": rule,
                                                                     "timezone": "Asia/Kolkata"}, expect=201).json()
    insts = sorted(c.instances("SCH-06", s["id"], api), key=lambda i: i["opens_at"])
    today = insts[0]
    sleep_until(parse_ts(today["closes_at"]) + timedelta(seconds=15), "for the first occurrence to close")
    wait_for(lambda: c.scalar("SELECT status FROM assessment_instances WHERE id=:i", i=today["id"]) == "closed", 40, 2)
    hist = c.q("SELECT i.status, a.user_id, a.status FROM assessment_instances i JOIN assessment_assignments a ON "
               "a.instance_id=i.id WHERE i.id=:i ORDER BY a.user_id", i=today["id"])
    # cancel a single future occurrence and let the REAL worker run run_schedules (slow job, every 60 s)
    one = insts[1]
    r = api.post(f"/instances/{one['id']}/cancel")
    t_cancel = api.server_now()

    def ran_after():
        last = c.scalar("SELECT value->>'last_slow_tick' FROM system_state WHERE key='worker.heartbeat'")
        return last and parse_ts(last) > t_cancel + timedelta(seconds=1)
    wait_for(ran_after, 80, 3)
    st = c.scalar("SELECT status FROM assessment_instances WHERE id=:i", i=one["id"])
    asg = c.q("SELECT DISTINCT status FROM assessment_assignments WHERE instance_id=:i", i=one["id"])
    c.rec.check("CANCEL-c single occurrence survives worker", f"SCH-06 sched#{s['id']} inst#{one['id']}",
                "Assessment Manager + live worker", "cancel one future occurrence of a daily series, wait for the "
                "worker's next run_schedules tick", "occurrence stays cancelled (not regenerated)",
                r.status_code == 200 and st == "cancelled", f"HTTP {r.status_code}; after worker tick status={st} "
                f"assignment statuses={asg}", server_time=api.server_now().isoformat())
    # pause (deactivate) = cancel future occurrences; history unchanged
    r = api.post(f"/schedules/{s['id']}/deactivate")
    after = {i["id"]: i for i in c.instances("SCH-06", s["id"], api)}
    hist2 = c.q("SELECT i.status, a.user_id, a.status FROM assessment_instances i JOIN assessment_assignments a ON "
                "a.instance_id=i.id WHERE i.id=:i ORDER BY a.user_id", i=today["id"])
    fut = [i for k, i in after.items() if k != today["id"]]
    c.rec.check("CANCEL-d future occurrences (pause)", f"SCH-06 sched#{s['id']}", "Assessment Manager (admin)",
                "POST /schedules/{id}/deactivate", "future occurrences cancelled; closed occurrence and its assignments "
                "unchanged", r.status_code == 200 and all(i["status"] == "cancelled" for i in fut) and hist == hist2
                and after[today["id"]]["status"] == "closed",
                f"HTTP {r.status_code} {r.json()}; future statuses={sorted({i['status'] for i in fut})}; history "
                f"unchanged={hist == hist2} ({hist2[:2]}...)")
    n0 = len(after)
    created = _run_generate_inprocess(c, s["id"])
    put = api.put(f"/schedules/{s['id']}", json={"frequency": "daily", "rule": rule, "timezone": "Asia/Kolkata"})
    active = c.scalar("SELECT is_active FROM assessment_schedules WHERE id=:s", s=s["id"])
    after2 = c.instances("SCH-06", s["id"], api)
    c.rec.check("REC-PAUSE no new instances", f"SCH-06 sched#{s['id']}", "scheduler (in-process) + admin",
                "run the scheduler on the paused schedule", "0 created; no scheduled instance",
                created == 0 and len(after2) == n0 and not [i for i in after2 if i["status"] == "scheduled"],
                f"created={created} instances {n0}->{len(after2)}")
    c.rec.add("REC-RESUME documented", f"SCH-06 sched#{s['id']}", "Assessment Manager (admin)",
              "PUT /schedules/{id} on a deactivated schedule (there is no reactivate endpoint)",
              "documented behaviour: a deactivated schedule stays inactive; resume = create a new schedule",
              f"HTTP {put.status_code} is_active={active} instances_created={put.json().get('instances_created')}",
              "PASS" if put.status_code == 200 and not active else "FAIL")


# =============================================================================== eligibility / bypass / capacity

def t08_eligibility(c: Ctx) -> None:
    iid = c.shared.get("sch07_published")
    asg = sorted(x[0] for x in c.q("SELECT user_id FROM assessment_assignments WHERE instance_id=:i", i=iid))
    c.rec.check("ELIG-a targets", f"SCH-07 inst#{iid}", "scheduler", "department target QA Automation",
                f"assigned = active QA people {c.active}; deactivated/pending {c.excluded} excluded",
                asg == c.active, f"assigned={asg}")
    n0 = c.notifs(f"assign:{iid}:{c.uid('qa.sched1')}")
    r = c.api.post(f"/instances/{iid}/assign", json={"user_ids": [c.uid("qa.sched1")] * 2 + [c.uid("qa.sched2")]})
    n1 = c.notifs(f"assign:{iid}:{c.uid('qa.sched1')}")
    c.rec.check("ELIG-b duplicate recipients", f"SCH-07 inst#{iid}", "Assessment Manager (admin)",
                "assign [sched1, sched1, sched2] (already assigned)", "assigned 0; still one assignment + one "
                "notification each", r.status_code == 200 and r.json().get("assigned") == 0 and len(n0) == len(n1) == 1,
                f"HTTP {r.status_code} {r.json()} notifications {len(n0)}->{len(n1)}")
    bad = [c.uid("qa.inactive"), c.uid("qa.pending")]
    r = c.api.post(f"/instances/{iid}/assign", json={"user_ids": bad})
    asg2 = sorted(x[0] for x in c.q("SELECT user_id FROM assessment_assignments WHERE instance_id=:i", i=iid))
    c.rec.check("ELIG-c manual assign ineligible", f"SCH-07 inst#{iid}", "Assessment Manager (admin)",
                "POST /instances/{id}/assign with a deactivated and a pending-invitation user",
                "refused (422) and nobody assigned", r.status_code == 422 and asg2 == asg,
                f"HTTP {r.status_code} {str(r.json())[:160]}; assigned now={asg2}")
    for role in ("manager", "department_head"):
        r = c.api.post(f"/assessments/{c.aid('SCH-01')}/schedules", who=role,
                       json={"frequency": "once", "rule": {"once_at": to_ist_local(utcnow() + timedelta(days=1)),
                                                            "window_minutes": 30}})
        c.rec.check(f"ELIG-d scoped {role} schedules other department", "SCH-01 (QA Automation)", role,
                    "POST schedule for another department's assessment",
                    "403 (scheduling needs assessments.manage, which department-scoped roles do not hold)",
                    r.status_code == 403, f"HTTP {r.status_code}")


def t09_bypass(c: Ctx) -> None:
    T = "BYPASS"
    cases = [("before publish", c.shared.get("sch07_unpublished"), "qa.sched1", (403,)),
             ("before open", c.shared.get("sch07_published"), "qa.sched1", (409,)),
             ("not targeted (demo employee)", c.shared.get("sch14_iid"), "employee", (403,)),
             ("attempts exhausted", c.shared.get("sch14_iid"), "qa.sched1", (409,)),
             ("cancelled session", c.shared.get("cancelled_published"), "qa.sched2", (409,))]
    for label, iid, who, exp in cases:
        r = c.api.post(f"/exams/{iid}/start", who=who if who == "employee" else c.email(who))
        c.rec.check(f"{T} {label}", f"inst#{iid}", who, "POST /exams/{id}/start", f"refused {exp}",
                    r.status_code in exp, f"HTTP {r.status_code} {r.json().get('detail')}")
    now = c.api.server_now()
    s, inst = c.once("SCH-10", now - timedelta(minutes=1), 30)
    r = c.start("qa.proctor", inst["id"])
    c.rec.check(f"{T} proctored without device check", f"SCH-10 inst#{inst['id']}", "Employee qa.proctor",
                "POST start without device check", "412", r.status_code == 412, f"HTTP {r.status_code} {r.json().get('detail')}")
    d = c.api.post(f"/exams/{inst['id']}/device-check", who=c.email("qa.proctor"),
                   json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    r = c.start("qa.proctor", inst["id"])
    if r.status_code == 200:
        c.submit("qa.proctor", r.json())
    c.rec.check(f"{T} proctored after device check (API only)", f"SCH-10 inst#{inst['id']}", "Employee qa.proctor",
                "POST device-check (flags reported by browser) then start", "200", r.status_code == 200,
                f"device-check {d.status_code}, start {r.status_code}")
    s, inst = c.once("SCH-11", now - timedelta(minutes=1), 30)
    c.api.post(f"/exams/{inst['id']}/device-check", who=c.email("qa.proctor"),
               json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    r = c.start("qa.proctor", inst["id"])
    acts = []
    if r.status_code == 200:
        aid = r.json()["attempt"]["id"]
        for _ in range(3):
            e = c.api.post(f"/attempts/{aid}/proctoring-events", who=c.email("qa.proctor"),
                           json={"event_type": "tab_switch", "source": "browser"})
            acts.append(e.json().get("action"))
        att = c.q("SELECT status, submit_reason FROM attempts WHERE id=:a", a=aid)
    else:
        att = []
    c.rec.check("PROCTOR SCH-11 policy", f"SCH-11 inst#{inst['id']}", "Employee qa.proctor",
                "3 tab_switch events (policy warn, final_warn, submit; auto_submit true)",
                "3rd tab switch auto-submits the attempt", bool(att) and att[0][0] != "in_progress",
                f"start {r.status_code}; actions={acts}; attempt={att}")


def _norm(t: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\W_]+", " ", (t or "").lower())).strip()


def t10_capacity(c: Ctx) -> None:
    aid9 = c.aid("SCH-09")
    v = c.api.post(f"/assessments/{aid9}/validate")
    p = c.api.post(f"/assessments/{aid9}/publish")
    det = p.json().get("detail") if p.status_code != 200 else {}
    cap = det.get("capacity", {}) if isinstance(det, dict) else {}
    ninst = c.scalar("SELECT count(*) FROM assessment_instances WHERE assessment_id=:a", a=aid9)
    nalloc = c.scalar("SELECT count(*) FROM question_allocations WHERE instance_id IN (SELECT id FROM "
                      "assessment_instances WHERE assessment_id=:a)", a=aid9)
    c.rec.check("CAP-a SCH-09 shortage", f"SCH-09 a#{aid9}", "Assessment Manager (admin)",
                "validate + publish a unique-paper assessment needing 6 x 6 = 36 questions from a 32-question pool",
                "409 with breakdown (employees, required, eligible, rows); no instance, no allocation",
                v.status_code == 409 and p.status_code == 409 and cap.get("eligible") == 32 and ninst == 0 and nalloc == 0,
                f"validate {v.status_code}, publish {p.status_code}, employees={cap.get('employees')} required="
                f"{cap.get('required')} eligible={cap.get('eligible')} (32 = duplicate not counted) instances={ninst} "
                f"allocations={nalloc}", detail=det)
    now = c.api.server_now()
    s, inst = c.once("SCH-12", now + timedelta(hours=1), 60)
    iid = inst["id"]
    rows = c.q("SELECT a.user_id, q.id, q.title, q.scenario FROM question_allocations a JOIN questions q ON "
               "q.id=a.question_id WHERE a.instance_id=:i AND a.attempt_no=1", i=iid)
    papers: dict[int, list] = {}
    for u, qid, title, scen in rows:
        papers.setdefault(u, []).append((qid, hashlib.sha256(_norm(f"{title} {scen or ''}").encode()).hexdigest()))
    users = sorted(papers)
    overlap_ids = overlap_txt = 0
    for i, a in enumerate(users):
        for b in users[i + 1:]:
            overlap_ids += len({x[0] for x in papers[a]} & {x[0] for x in papers[b]})
            overlap_txt += len({x[1] for x in papers[a]} & {x[1] for x in papers[b]})
    all_ids = {x[0] for p_ in papers.values() for x in p_}
    dup_pair = {c.st["questions"]["ids"][0], c.st["questions"]["duplicate_id"]}
    rep = c.api.get(f"/instances/{iid}/allocation").json()
    c.rec.check("CAP-b SCH-12 zero overlap", f"SCH-12 inst#{iid}", "scheduler + DB",
                f"unique papers (4 q) for {len(c.active)} QA employees; pairwise Q(A)∩Q(B) from question_allocations",
                "one paper per employee, every pairwise intersection empty by id AND by normalised text; Q01 and its "
                "re-ordered duplicate never both used", users == c.active and all(len(p_) == 4 for p_ in papers.values())
                and overlap_ids == 0 and overlap_txt == 0 and not dup_pair <= all_ids,
                f"papers={len(users)} sizes={sorted({len(p_) for p_ in papers.values()})} id_overlaps={overlap_ids} "
                f"text_overlaps={overlap_txt} dup_pair_both_used={dup_pair <= all_ids} api_verification_ok="
                f"{(rep.get('verification') or {}).get('ok')}",
                detail={"papers": {u: [x[0] for x in p_] for u, p_ in papers.items()}})
    c.shared["sch12_iid"] = iid
    n0 = c.scalar("SELECT count(*) FROM question_allocations WHERE instance_id=:i", i=iid)
    q0 = c.q("SELECT user_id, question_id FROM question_allocations WHERE instance_id=:i ORDER BY 1,2", i=iid)
    o = now + timedelta(hours=2)
    r = c.api.post(f"/instances/{iid}/reschedule", json={"opens_at": o.isoformat(),
                                                          "closes_at": (o + timedelta(hours=1)).isoformat()})
    c.rec.check("RESCHED-d with allocations", f"SCH-12 inst#{iid}", "Assessment Manager (admin)",
                "reschedule a unique-paper session with allocations", "200; allocations unchanged",
                r.status_code == 200 and c.q("SELECT user_id, question_id FROM question_allocations WHERE instance_id=:i "
                                             "ORDER BY 1,2", i=iid) == q0,
                f"HTTP {r.status_code}; allocation rows {n0} unchanged")


def t11_worker(c: Ctx) -> None:
    a = c.api.get("/system/automation").json()
    w = a["worker"]
    names = [j["name"] for j in a["jobs"]]
    c.rec.check("WORKER-a heartbeat", "/api/system/automation", "Super Admin", "GET automation",
                "worker healthy, heartbeat recent; jobs listed", bool(w.get("healthy")) and "run_schedules" in names
                and "publish_instances" in names, f"healthy={w.get('healthy')} last_seen={w.get('last_seen')} "
                f"server_now={a['server_now']} jobs={names}", server_time=a["server_now"])
    h = c.api.get("/system/automation/history", params={"page": 1, "page_size": 5}).json()
    c.rec.check("WORKER-b history", "/api/system/automation/history", "Super Admin", "GET history",
                "paged job-run history", "items" in h, f"total={h.get('total')}")
    before = c.scalar("SELECT count(*) FROM assessment_instances WHERE assessment_id IN (SELECT id FROM assessments "
                      "WHERE name LIKE 'QA-%')")
    t0 = c.api.server_now()
    r = c.api.post("/system/automation/jobs/run_schedules/run")
    got = wait_for(lambda: c.scalar("SELECT count(*) FROM job_runs WHERE job='run_schedules' AND trigger='manual' AND "
                                    "started_at >= :t", t=t0), 45, 2)
    after = c.scalar("SELECT count(*) FROM assessment_instances WHERE assessment_id IN (SELECT id FROM assessments "
                     "WHERE name LIKE 'QA-%')")
    c.rec.check("WORKER-c manual run + idempotent", "run_schedules", "Super Admin",
                "POST /system/automation/jobs/run_schedules/run; wait for the worker",
                "202; run logged with trigger manual; QA instance count unchanged (idempotent)",
                r.status_code == 202 and bool(got) and before == after,
                f"HTTP {r.status_code}; manual runs logged={got}; QA instances {before}->{after}")
    r1 = c.api.post("/system/automation/jobs/run_schedules/enabled", json={"enabled": False})
    off = next(j for j in c.api.get("/system/automation").json()["jobs"] if j["name"] == "run_schedules")["enabled"]
    r2 = c.api.post("/system/automation/jobs/run_schedules/enabled", json={"enabled": True})
    on = next(j for j in c.api.get("/system/automation").json()["jobs"] if j["name"] == "run_schedules")["enabled"]
    c.rec.check("WORKER-d pause/resume job", "run_schedules", "Super Admin", "disable then re-enable the job",
                "enabled false then true", r1.status_code == 200 and r2.status_code == 200 and off is False and on is True,
                f"HTTP {r1.status_code}/{r2.status_code} enabled {off}->{on}")


# =============================================================================== lifecycle

def t_lifecycle(c: Ctx) -> None:
    T = "LC"  # noqa: F841
    tag = utcnow().strftime("%Y%m%d%H%M%S")
    dept, skill = c.st["department_id"], c.st["skill_id"]
    body = {"name": f"QA-LC Lifecycle {tag}", "kind": "custom", "department_id": dept,
            "settings": {"blueprint": [{"skill_id": skill, "count": 99}], "reminders_minutes": []},
            "targets": {"department_ids": [dept]}}
    a = c.api.post("/assessments", json=body, expect=201).json()
    aid = a["id"]
    steps = [("draft", a["lifecycle"] == "draft", a["lifecycle"])]
    v = c.api.post(f"/assessments/{aid}/validate")
    lc = c.api.get(f"/assessments/{aid}").json()["lifecycle"]
    steps.append(("Draft->Validation (failing pool check)", v.status_code == 409 and lc == "validation", f"{v.status_code} {lc}"))
    p = c.api.post(f"/assessments/{aid}/publish")
    steps.append(("Validation->Published forbidden while failing", p.status_code == 409, str(p.status_code)))
    body["settings"]["blueprint"][0]["count"] = 3
    c.api.put(f"/assessments/{aid}", json=body, expect=200)
    lc = c.api.get(f"/assessments/{aid}").json()["lifecycle"]
    steps.append(("Validation->Draft (edit clears validation)", lc == "draft", lc))
    p = c.api.post(f"/assessments/{aid}/publish")
    steps.append(("Draft->Published (no sessions)", p.status_code == 200 and p.json()["lifecycle"] == "published",
                  f"{p.status_code} {p.json().get('lifecycle')}"))
    now = c.api.server_now()
    sch = c.api.post(f"/assessments/{aid}/schedules", json={"frequency": "once", "rule": {
        "once_at": to_ist_local(now + timedelta(hours=3)), "publish_at": to_ist_local(now + timedelta(hours=2)),
        "window_minutes": 60}, "timezone": "Asia/Kolkata"}, expect=201).json()
    inst = [i for i in c.api.get("/instances", params={"assessment_id": aid}).json() if i["schedule_id"] == sch["id"]][0]
    lc = c.api.get(f"/assessments/{aid}").json()["lifecycle"]
    steps.append(("Published->Scheduled (future publication)", lc == "scheduled" and inst["lifecycle"] == "scheduled",
                  f"assessment {lc}, instance {inst['lifecycle']}"))
    pn = c.api.post(f"/instances/{inst['id']}/publish-now")
    steps.append(("Scheduled->Published (publish-now)", pn.json().get("lifecycle") == "published",
                  str(pn.json().get("lifecycle"))))
    pn2 = c.api.post(f"/instances/{inst['id']}/publish-now")
    steps.append(("Published->publish-now again forbidden", pn2.status_code == 409, str(pn2.status_code)))
    rs = c.api.post(f"/instances/{inst['id']}/reschedule", json={"opens_at": (now - timedelta(minutes=1)).isoformat(),
                                                                  "closes_at": (now + timedelta(minutes=60)).isoformat()})
    lc = c.api.get(f"/assessments/{aid}").json()["lifecycle"]
    steps.append(("Published->Active (opening reached)", rs.json().get("lifecycle") == "active" and lc == "active",
                  f"instance {rs.json().get('lifecycle')}, assessment {lc}"))
    cc = c.api.post(f"/instances/{inst['id']}/cancel")
    lc = c.api.get(f"/assessments/{aid}").json()["lifecycle"]
    steps.append(("Active (no attempts)->Cancelled", cc.json().get("lifecycle") == "cancelled" and lc == "cancelled",
                  f"instance {cc.json().get('lifecycle')}, assessment {lc}"))
    cc2 = c.api.post(f"/instances/{inst['id']}/cancel")
    steps.append(("Cancelled->cancel again forbidden", cc2.status_code == 409, str(cc2.status_code)))
    pnc = c.api.post(f"/instances/{inst['id']}/publish-now")
    steps.append(("Cancelled->publish-now forbidden", pnc.status_code == 409, str(pnc.status_code)))
    t03 = c.shared.get("t03_iid")
    if t03:
        li = c.api.get(f"/instances/{t03}").json()["lifecycle"]
        steps.append(("Active->Completed (SCH-13 boundary session after close)", li == "completed", li))
    ar = c.api.post(f"/assessments/{aid}/archive")
    steps.append(("->Archived", ar.json().get("lifecycle") == "archived", str(ar.json().get("lifecycle"))))
    ed = c.api.put(f"/assessments/{aid}", json=body)
    steps.append(("Archived->edit forbidden", ed.status_code == 409, str(ed.status_code)))
    pa = c.api.post(f"/assessments/{aid}/publish")
    steps.append(("Archived->publish forbidden", pa.status_code == 409, f"{pa.status_code} "
                  f"status after={c.api.get(f'/assessments/{aid}').json()['status']}"))
    sa = c.api.post(f"/assessments/{aid}/schedules", json={"frequency": "once", "rule": {
        "once_at": to_ist_local(now + timedelta(hours=5)), "window_minutes": 60}})
    steps.append(("Archived->new schedule forbidden", sa.status_code == 409, str(sa.status_code)))
    tpl = c.api.post("/assessments", json={**body, "name": f"QA-LC Template {tag}", "is_template": True}, expect=201).json()
    tp = c.api.post(f"/assessments/{tpl['id']}/publish")
    steps.append(("Template->publish forbidden", tp.status_code == 409, str(tp.status_code)))
    for label, ok, actual in steps:
        c.rec.check(f"{T} {label}", f"QA-LC a#{aid}", "Assessment Manager (admin)", label, label.split(" (")[0],
                    ok, actual, group="lifecycle")


# =============================================================================== main

def main() -> None:
    p = base_args("Scheduling / lifecycle API tests on the gate stack")
    p.add_argument("--quick", action="store_true", help="skip the long wall-clock waits")
    p.add_argument("--name", default="scheduling_api_tests")
    p.add_argument("--pytest-boundaries-passed", action="store_true",
                   help="mark the clock.set_now boundary pytest as PASS (set by the e2e runner after running pytest)")
    args = p.parse_args()
    url = gate_db_url(args.allow_db)
    app_env(url)
    sf = session_factory(url)
    state = read_state()
    if not state:
        raise SystemExit("Run setup_scheduling_test first (docs/qa-evidence/qa_setup_state.json missing)")
    api = Api(args.api)
    rec = Recorder(args.name, ENV)
    c = Ctx(api, sf, state, rec)
    c.shared["pytest_boundaries"] = args.pytest_boundaries_passed
    started = api.server_now()
    print(f"server_now={started.isoformat()} ({ist_fmt(started)})", flush=True)
    threads = []
    if not args.quick:
        threads = [threading.Thread(target=c.run, args=("SCH-TEST-01", t01_future_publication)),
                   threading.Thread(target=c.run, args=("SERIES", t_series))]
        [t.start() for t in threads]
    else:
        rec.add("SCH-TEST-01", "SCH-02", "-", "real-worker end-to-end", "publish/open/close on the wall clock",
                "skipped (--quick)", "NOT YET RUN")
    c.run("SCH-TEST-03", t03_boundaries)
    c.run("SCH-TEST-02", t02_publish_after_open)
    c.run("SCH-TEST-04", t04_deadline)
    c.run("REC", t05_recurrence)
    c.run("REC-MONTHLY preview", t05_monthly_preview)
    c.run("REC-IDEMPOTENT", t05_idempotency)
    c.run("CAP", t10_capacity)
    c.run("RESCHED", t06_reschedule)
    c.run("CANCEL", t07_cancel)
    c.run("ELIG", t08_eligibility)
    c.run("BYPASS", t09_bypass)
    c.run("WORKER", t11_worker)
    c.run("LC", t_lifecycle)
    c.run("RESCHED-g/h", t06_reschedule_closed_and_cancelled)
    for t in threads:
        t.join()
    if c.shared.get("t01_iid"):
        c.run("CANCEL-f", t07_cancel_completed, c.shared["t01_iid"])
    c.run("CANCEL-g", t07_cancel_persists)
    rec.add("EMAIL delivery", "all queued e-mail jobs", "-", "SMTP delivery of queued jobs",
            "e-mails delivered", "no SMTP server / Mailpit (Docker cannot start); queue rows verified instead",
            "BLOCKED")
    rec.add("PROCTOR physical devices", "SCH-10/11", "-", "real camera / microphone in a browser",
            "camera + microphone captured", "API-level device-check flags only", "NOT YET RUN")
    rec.add("DOCKER stack", "-", "-", "docker compose stack", "stack runs", "Docker cannot start on this machine",
            "BLOCKED")
    js, md = rec.write({"started": started.isoformat(), "finished": api.server_now().isoformat(),
                        "api_calls": len(api.calls), "shared": {k: v for k, v in c.shared.items()
                                                                 if isinstance(v, (int, str, list, bool))}})
    print("\nRESULTS:", rec.counts(), "->", js, md)


if __name__ == "__main__":
    main()
