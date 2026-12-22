"""Shared helpers for the TALVO QA tools.

* ``Api``        - small HTTP client for the gate API (default http://localhost:8002); logs in once per account and
                   re-uses the token (the login throttle is 10/min per IP+e-mail), never logs or stores tokens.
* ``gate_db_url`` - URL of the gate database. Order: env ``QA_DATABASE_URL``; else attach (attach only, never stop)
                   to the local pgserver data directory (env ``QA_PGDATA`` or the default below) and use database
                   ``itap_gate``.
* ``guard_db``   - refuses any database other than ``itap_gate`` (or an explicit ``--allow-db`` name), and
                   ALWAYS refuses ``itap_demo``. Create people with the roles in ``ACCOUNTS`` first.
* ``app_env``    - exports DATABASE_URL / SECRET_KEY / ENCRYPTION_KEY (read from the repository ``.env``) so app code
                   (worker job functions, ``hash_password`` ...) can run in-process against the gate database. Must be
                   called before importing anything from ``app``.
* ``Recorder``   - collects test rows and writes sanitized JSON + Markdown evidence under ``docs/qa-evidence/``.

Secrets (passwords, tokens, keys) are read programmatically and never printed or written.
Every QA object is tagged: names start with ``QA-``, people use ``qa.*@qa.itap.local`` and live in the
department ``QA Automation``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent
ENV_FILE = REPO_DIR / ".env"
EVIDENCE_DIR = REPO_DIR / "docs" / "qa-evidence"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_API = "http://localhost:8002"
GATE_DB = "itap_gate"
FORBIDDEN_DB = "itap_demo"
FORBIDDEN_DBS = {FORBIDDEN_DB, "skill" + "orbit_demo"}  # the demo database under its earlier name too
DEFAULT_PGDATA = (r"C:\Users\ADITYA~1.BHA\AppData\Local\Temp\claude\7e1f9513556966f4"
                  r"\677dfda0-e18c-47a8-80bf-93478f7e922b\scratchpad\pgdata-demo2")

QA_PREFIX = "QA-"
QA_DEPT = "QA Automation"
QA_DOMAIN = "qa.itap.local"
QA_SKILL = "QA-Scheduling Skill"
IST = ZoneInfo("Asia/Kolkata")
UTC = timezone.utc

ACCOUNTS = {
    "admin": "admin@itap.local",
    "assessment_manager": "assessment.manager@qa.itap.local",
    "department_head": "department.head@qa.itap.local",
    "manager": "manager@qa.itap.local",
    "reviewer": "reviewer@qa.itap.local",
    "reviewer_platform": "reviewer.platform@qa.itap.local",
    "performance_reviewer": "performance.reviewer@qa.itap.local",
    "employee": "employee@qa.itap.local",
}


# --------------------------------------------------------------------------- secrets / environment

def read_env(path: Path = ENV_FILE) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def password() -> str:
    """Demo / QA account password (SEED_ADMIN_PASSWORD from .env). Never print it."""
    pw = read_env().get("SEED_ADMIN_PASSWORD", "")
    if not pw:
        raise SystemExit("SEED_ADMIN_PASSWORD is not set in .env")
    return pw


def db_name(url: str) -> str:
    return url.split("?", 1)[0].rsplit("/", 1)[-1]


def guard_db(url: str, allow_db: str | None = None) -> str:
    name = db_name(url)
    if name in FORBIDDEN_DBS:
        raise SystemExit(f"REFUSED: {FORBIDDEN_DB} is the original demo database and must never be touched")
    if name != GATE_DB and name != (allow_db or GATE_DB):
        raise SystemExit(f"REFUSED: target database is '{name}'; only '{GATE_DB}' (or --allow-db <name>) is allowed")
    return name


def gate_db_url(allow_db: str | None = None) -> str:
    url = os.environ.get("QA_DATABASE_URL")
    if not url:
        try:
            import pgserver  # the pgserver python (v312) has it; the app venv does not
        except ImportError:
            raise SystemExit("Set QA_DATABASE_URL or run with the pgserver python (it attaches to the gate server)")
        srv = pgserver.get_server(os.environ.get("QA_PGDATA", DEFAULT_PGDATA), cleanup_mode=None)  # attach only
        base, _, query = srv.get_uri().partition("?")
        target = allow_db or GATE_DB
        url = base.rsplit("/", 1)[0] + "/" + target + ("?" + query if query else "")
    url = url.replace("postgresql://", "postgresql+psycopg://")
    guard_db(url, allow_db)
    return url


def app_env(url: str) -> None:
    """Export what app code needs to run in-process against the gate DB (values never printed)."""
    env = read_env()
    os.environ["DATABASE_URL"] = url
    os.environ["SECRET_KEY"] = env.get("SECRET_KEY", "")
    os.environ["ENCRYPTION_KEY"] = env.get("ENCRYPTION_KEY", "")
    os.environ.setdefault("FRONTEND_URL", "http://localhost:5175")
    os.environ.setdefault("EVIDENCE_DIR", str(Path(os.environ.get("TEMP", "/tmp")) / "itap-qa-evidence"))


def session_factory(url: str):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    guard_db(url, os.environ.get("QA_ALLOW_DB"))
    eng = create_engine(url, pool_pre_ping=True)
    return sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)


def base_args(desc: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=desc)
    p.add_argument("--api", default=os.environ.get("QA_API", DEFAULT_API), help="gate API base URL")
    p.add_argument("--allow-db", default=None, help="explicit database name other than itap_gate "
                                                    "(never itap_demo)")
    return p


# --------------------------------------------------------------------------- time

def utcnow() -> datetime:
    return datetime.now(UTC)


def to_ist_local(dt: datetime) -> str:
    """Naive local Asia/Kolkata wall-clock string with seconds, as the schedule rule expects."""
    return dt.astimezone(IST).replace(tzinfo=None).isoformat(timespec="seconds")


def parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def ist_fmt(dt: datetime | str | None) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, str):
        dt = parse_ts(dt)
    return dt.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S IST")


def sleep_until(t: datetime, label: str = "") -> None:
    delta = (t - utcnow()).total_seconds()
    if delta > 0:
        if delta > 5:
            print(f"    ... waiting {delta:.0f}s {label}", flush=True)
        time.sleep(delta)


# --------------------------------------------------------------------------- API client

_TOKENS: dict[str, str] = {}
SECRET_KEYS = re.compile(r"token|password|secret|authorization", re.I)


def sanitize(obj):
    """Drop anything that looks like a credential; keep the evidence readable."""
    if isinstance(obj, dict):
        return {k: ("<redacted>" if SECRET_KEYS.search(str(k)) else sanitize(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(x) for x in obj]
    if isinstance(obj, str) and "token=" in obj:
        return re.sub(r"token=[^&\s\"]+", "token=<redacted>", obj)
    return obj


class ApiError(AssertionError):
    pass


class Api:
    def __init__(self, base: str = DEFAULT_API):
        import httpx
        self.base = base.rstrip("/")
        self.http = httpx.Client(base_url=self.base + "/api", timeout=60)
        self.calls: list[dict] = []

    def token(self, email: str) -> str:
        if email not in _TOKENS:
            r = self.http.post("/auth/login", json={"email": email, "password": password()})
            if r.status_code != 200:
                raise ApiError(f"login failed for {email}: HTTP {r.status_code} {sanitize(r.text)[:200]}")
            _TOKENS[email] = r.json()["access_token"]
        return _TOKENS[email]

    def forget(self, email: str) -> None:
        _TOKENS.pop(email, None)

    def call(self, method: str, path: str, who: str | None = "admin", expect=None, **kw):
        email = ACCOUNTS.get(who, who) if who else None
        headers = dict(kw.pop("headers", {}) or {})
        if email:
            headers["Authorization"] = "Bearer " + self.token(email)
        r = self.http.request(method, path, headers=headers, **kw)
        self.calls.append({"method": method, "path": path, "as": email, "status": r.status_code,
                           "at": utcnow().isoformat()})
        if expect is not None:
            ok = r.status_code in (expect if isinstance(expect, (list, tuple, set)) else (expect,))
            if not ok:
                raise ApiError(f"{method} {path} as {email} -> {r.status_code} (expected {expect}): "
                               f"{sanitize(r.text)[:400]}")
        return r

    def get(self, path, who="admin", expect=200, **kw):
        return self.call("GET", path, who, expect, **kw)

    def post(self, path, who="admin", expect=None, **kw):
        return self.call("POST", path, who, expect, **kw)

    def put(self, path, who="admin", expect=None, **kw):
        return self.call("PUT", path, who, expect, **kw)

    def server_now(self) -> datetime:
        return parse_ts(self.http.get("/health").json()["server_time"])


# --------------------------------------------------------------------------- evidence

class Recorder:
    """Rows: Test ID | Assessment/instance | Role | Environment | Steps | Expected | Actual | Timestamp | Result |
    Evidence file. Result is PASS / FAIL / BLOCKED / NOT YET RUN."""

    def __init__(self, name: str, environment: str):
        self.name, self.environment = name, environment
        self.rows: list[dict] = []
        self.details: dict[str, object] = {}

    @property
    def evidence_file(self) -> str:
        return f"docs/qa-evidence/{self.name}.json"

    def add(self, test_id: str, target: str, role: str, steps: str, expected: str, actual: str, result: str,
            server_time: str | None = None, detail=None, group: str = "scheduling") -> dict:
        row = {"test_id": test_id, "target": target, "role": role, "environment": self.environment,
               "steps": steps, "expected": expected, "actual": actual,
               "timestamp": server_time or utcnow().isoformat(timespec="seconds"),
               "result": result, "evidence": self.evidence_file, "group": group}
        self.rows.append(row)
        if detail is not None:
            self.details[f"{test_id}#{len(self.rows)}"] = sanitize(detail)
        mark = {"PASS": "ok  ", "FAIL": "FAIL", "BLOCKED": "BLKD"}.get(result, result[:4])
        print(f"  [{mark}] {test_id}: {expected[:90]} -> {actual[:120]}", flush=True)
        return row

    def check(self, test_id: str, target: str, role: str, steps: str, expected: str, ok: bool, actual: str,
              **kw) -> bool:
        self.add(test_id, target, role, steps, expected, actual, "PASS" if ok else "FAIL", **kw)
        return ok

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.rows:
            out[r["result"]] = out.get(r["result"], 0) + 1
        return out

    def write(self, extra: dict | None = None) -> tuple[Path, Path]:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        js = EVIDENCE_DIR / f"{self.name}.json"
        md = EVIDENCE_DIR / f"{self.name}.md"
        payload = {"run": self.name, "environment": self.environment, "written_at": utcnow().isoformat(),
                   "counts": self.counts(), "rows": self.rows, "details": self.details, **sanitize(extra or {})}
        js.write_text(json.dumps(sanitize(payload), indent=2, default=str), encoding="utf-8")
        lines = [f"# QA evidence: {self.name}", "", f"Environment: {self.environment}", "",
                 f"Counts: {self.counts()}", "",
                 "| Test ID | Assessment/instance | Role | Steps | Expected | Actual | Timestamp (server) | Result |",
                 "|---|---|---|---|---|---|---|---|"]
        for r in self.rows:
            cells = [r["test_id"], r["target"], r["role"], r["steps"], r["expected"], r["actual"], r["timestamp"],
                     r["result"]]
            lines.append("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cells) + " |")
        md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return js, md


def write_json(name: str, data) -> Path:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    p = EVIDENCE_DIR / name
    p.write_text(json.dumps(sanitize(data), indent=2, default=str), encoding="utf-8")
    return p


def read_state() -> dict:
    p = EVIDENCE_DIR / "qa_setup_state.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def wait_for(fn, timeout: float, interval: float = 1.0):
    """Poll fn() until truthy or timeout; returns the last value."""
    end = time.time() + timeout
    val = fn()
    while not val and time.time() < end:
        time.sleep(interval)
        val = fn()
    return val


__all__ = ["Api", "ApiError", "Recorder", "ACCOUNTS", "QA_PREFIX", "QA_DEPT", "QA_DOMAIN", "QA_SKILL", "IST", "UTC",
           "gate_db_url", "guard_db", "app_env", "session_factory", "base_args", "utcnow", "to_ist_local",
           "parse_ts", "ist_fmt", "sleep_until", "write_json", "read_state", "wait_for", "timedelta", "password"]
