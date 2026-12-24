"""People & Onboarding: from an uploaded resume to a working account.

draft/uploaded -> (read by the worker) -> review -> pending_approval -> approved -> account_created -> the person signs in.
Nothing here signs anyone up by itself: a person with the right to approve does. The account and its temporary password come
from the same code as every other employee account (employees.service), so there is one way to get an account and one e-mail."""
import logging

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.orm import Session, aliased

from ...core import clock
from ...core.security import CurrentUser, current_user_for
from ...models import (Department, DepartmentCompetency, Designation, DesignationCompetency, EmailNotificationJob, EmployeeProfile,
                       EmployeeSkillProfile, ExpertiseTopic, OnboardingRecord, Resume, ResumeSkill, Skill, SystemSetting, User, UserTopic)
from ...schemas.common import _email
from ...services.audit import audit
from ...utils import iso
from ...utils.pagination import PageParams, count, envelope
from ...utils.tables import parse_table
from ..employees.service import apply_temp_password, create_employee
from ..employees.schemas import EmployeeIn
from ..notifications.service import can_send_email, notify
from ..organization.listing import like
from ..recruitment.credentials import new_password
from . import resumes
from .schemas import BulkEditIn, RecordIn, RulesIn

log = logging.getLogger("itap.onboarding")
R = OnboardingRecord
OPEN = ("draft", "uploaded", "processing", "failed", "review", "pending_approval", "approved")
EDITABLE = ("draft", "failed", "review")
APPROVE = "onboarding.approve"
INLINE = 5        # accounts made while the approver waits; the worker makes the rest
TURN = 25         # accounts per worker turn: hashing a password is deliberately slow
IMPORT_MAX_ROWS = 1000
TEMPLATE_CODE = "temp_password"

# What HR sees. The account's own progress is read from the account and the e-mail queue each time, so it is never stale.
STAGES = {
    "draft": "Draft", "uploaded": "Resume uploaded", "processing": "Processing", "failed": "Resume not readable", "review": "Review required",
    "pending_approval": "Pending approval", "approved": "Approved", "account_failed": "Account not created", "account_created": "Account created",
    "invited": "Invitation sent", "invite_failed": "Invitation failed", "active": "Active", "complete": "Onboarding complete",
    "inactive": "Inactive", "rejected": "Rejected",
}
GROUPS = {
    "processing": ("uploaded", "processing"), "review": ("draft", "review"), "approval": ("pending_approval",), "creating": ("approved",),
    "failed": ("failed", "account_failed", "invite_failed"), "invited": ("account_created", "invited", "active"), "complete": ("complete",),
    "rejected": ("rejected",),
}


def _latest_mail():
    m = (select(EmailNotificationJob.user_id, func.max(EmailNotificationJob.id).label("job_id"))
         .where(EmailNotificationJob.template_code == TEMPLATE_CODE).group_by(EmailNotificationJob.user_id).subquery())
    return m, aliased(EmailNotificationJob)


def _query():
    """(statement selecting record, stage and latest invitation e-mail; the stage expression)."""
    latest, mail = _latest_mail()
    knows = or_(select(UserTopic.id).where(UserTopic.user_id == R.user_id).exists(),
                select(ResumeSkill.id).join(Resume, Resume.id == ResumeSkill.resume_id)
                .where(Resume.record_id == R.id, ResumeSkill.status == "approved").exists())
    made = R.status == "account_created"
    stage = case(
        (and_(R.status == "approved", R.error.is_not(None)), "account_failed"),
        (~made, R.status),
        (or_(User.id.is_(None), User.status.in_(("inactive", "deleted"))), "inactive"),
        (and_(User.last_login_at.is_not(None), User.must_change_password.is_(False), knows), "complete"),
        (User.last_login_at.is_not(None), "active"),
        (mail.status == "sent", "invited"),
        (mail.status == "failed", "invite_failed"),
        else_="account_created")
    stmt = (select(R, stage.label("stage"), mail).select_from(R).outerjoin(User, User.id == R.user_id)
            .outerjoin(latest, latest.c.user_id == R.user_id).outerjoin(mail, mail.id == latest.c.job_id))
    return stmt, stage


def _scoped(cu: CurrentUser):
    stmt, stage = _query()
    return stmt.where(R.organization_id == cu.user.organization_id), stage


def get(db: Session, cu: CurrentUser, rid: int) -> OnboardingRecord:
    r = db.get(R, rid)
    if r is None or r.organization_id != cu.user.organization_id:
        raise HTTPException(404, "This onboarding record was not found")
    return r


def resume_of(db: Session, r: OnboardingRecord) -> Resume | None:
    return db.scalar(select(Resume).where(Resume.record_id == r.id).order_by(Resume.id.desc()).limit(1))


# ------------------------------------------------------------------------------------- what is missing or clashes

def _valid(email: str | None) -> bool:
    try:
        return bool(email) and bool(_email(email))
    except ValueError:
        return False


def problems(db: Session, records: list[OnboardingRecord]) -> dict[int, list[dict]]:
    """{record id: [{field, kind: missing | duplicate, message, user_id?, record_id?}]}, read once for the whole list."""
    waiting = [r for r in records if r.status in OPEN]
    out: dict[int, list[dict]] = {r.id: [] for r in records}
    emails, codes = {r.email for r in waiting if r.email}, {r.employee_code for r in waiting if r.employee_code}
    users = {e: (i, n) for i, n, e in db.execute(select(User.id, User.full_name, func.lower(User.email)).where(func.lower(User.email).in_(emails)))} if emails else {}
    taken = {c: (i, n) for i, n, c in db.execute(select(User.id, User.full_name, EmployeeProfile.employee_code)
             .join(EmployeeProfile, EmployeeProfile.user_id == User.id).where(EmployeeProfile.employee_code.in_(codes)))} if codes else {}
    twins = list(db.execute(select(R.id, R.email, R.employee_code, R.full_name).where(
        R.status.in_(OPEN), or_(R.email.in_(emails or {""}), R.employee_code.in_(codes or {""}))))) if emails or codes else []
    active_d = set(db.scalars(select(Department.id).where(Department.is_active.is_(True))))
    active_g = set(db.scalars(select(Designation.id).where(Designation.is_active.is_(True))))
    for r in waiting:
        mine = out[r.id]

        def add(field, kind, message, **more):
            mine.append({"field": field, "kind": kind, "message": message, **more})
        if not r.full_name:
            add("full_name", "missing", "Full name is missing")
        if not _valid(r.email):
            add("email", "missing", "Work e-mail is missing" if not r.email else "The e-mail address is not valid")
        if active_d and r.department_id not in active_d:
            add("department_id", "missing", "Department is missing")
        if active_g and r.designation_id not in active_g:
            add("designation_id", "missing", "Designation is missing")
        if r.email in users and users[r.email][0] != r.user_id:  # their own enrollment is not a duplicate
            uid, name = users[r.email]
            add("email", "duplicate", f"{name} already has an account with this e-mail", user_id=uid)
        if r.employee_code in taken and taken[r.employee_code][0] != r.user_id:
            uid, name = taken[r.employee_code]
            add("employee_code", "duplicate", f"Employee code {r.employee_code} belongs to {name}", user_id=uid)
        for tid, email, code, name in twins:
            if tid != r.id and r.email and email == r.email:
                add("email", "duplicate", f"The same e-mail is on another record ({name or 'no name yet'})", record_id=tid)
            elif tid != r.id and r.employee_code and code == r.employee_code:
                add("employee_code", "duplicate", f"The same employee code is on another record ({name or 'no name yet'})", record_id=tid)
    return out


# ------------------------------------------------------------------------------------- lists

def _names(db: Session, model, ids) -> dict:
    ids = {i for i in ids if i}
    label = User.full_name if model is User else model.name
    return dict(db.execute(select(model.id, label).where(model.id.in_(ids))).all()) if ids else {}


def _out(db: Session, found) -> list[dict]:
    records = [r for r, _, _ in found]
    issues = problems(db, records)
    d, g = _names(db, Department, [r.department_id for r in records]), _names(db, Designation, [r.designation_id for r in records])
    who = _names(db, User, [x for r in records for x in (r.manager_id, r.created_by, r.submitted_by, r.approved_by)])
    ids = [r.id for r in records] or [-1]
    files: dict[int, Resume] = {x.record_id: x for x in db.scalars(select(Resume).where(Resume.record_id.in_(ids)).order_by(Resume.id))}
    totals: dict[int, dict] = {}
    for rec, status, n, unmatched in db.execute(
            select(Resume.record_id, ResumeSkill.status, func.count(), func.sum(case((ResumeSkill.skill_id.is_(None), 1), else_=0)))
            .join(Resume, Resume.id == ResumeSkill.resume_id).where(Resume.record_id.in_(ids)).group_by(Resume.record_id, ResumeSkill.status)):
        t = totals.setdefault(rec, {"approved": 0, "pending": 0, "rejected": 0, "unmatched": 0})
        t[status] = n
        t["unmatched"] += int(unmatched or 0) if status == "pending" else 0
    out = []
    for r, stage, mail in found:
        f = files.get(r.id)
        out.append({
            "id": r.id, "full_name": r.full_name, "email": r.email, "employee_code": r.employee_code, "phone": r.phone,
            "department_id": r.department_id, "department": d.get(r.department_id), "designation_id": r.designation_id, "designation": g.get(r.designation_id),
            "manager_id": r.manager_id, "manager": who.get(r.manager_id), "joining_date": r.joining_date.isoformat() if r.joining_date else None,
            "stage": stage, "stage_label": STAGES[stage], "status": r.status, "error": r.error, "note": r.note, "user_id": r.user_id,
            "created_at": iso(r.created_at), "created_by": who.get(r.created_by), "submitted_by": who.get(r.submitted_by),
            "approved_by": who.get(r.approved_by), "approved_at": iso(r.approved_at), "activated_at": iso(r.activated_at),
            "problems": issues[r.id], "skills": totals.get(r.id) or {"approved": 0, "pending": 0, "rejected": 0, "unmatched": 0},
            "resume": resumes.resume_out(db, f),
            "invitation": {"status": mail.status, "sent_at": iso(mail.sent_at), "attempts": mail.attempts,
                           "error": mail.last_error} if mail is not None else None})
    return out


def list_records(db: Session, cu: CurrentUser, group: str | None, q: str | None, department_id: int | None, missing: bool, page: int | None,
                 page_size: int | None) -> dict:
    stmt, stage = _scoped(cu)
    if term := like(q):
        stmt = stmt.where(or_(*[func.lower(c).like(term, escape="\\") for c in (R.full_name, R.email, R.employee_code)]))
    if department_id:
        stmt = stmt.where(R.department_id == department_id)
    if missing:
        stmt = stmt.where(R.status.in_(OPEN), or_(R.full_name.is_(None), R.email.is_(None), R.department_id.is_(None), R.designation_id.is_(None)))
    counts = _counts(db, stmt, stage)
    if group and group in GROUPS:
        stmt = stmt.where(stage.in_(GROUPS[group]))
    elif group in STAGES:
        stmt = stmt.where(stage == group)
    p = PageParams(page or 1, page_size or 25, cap=200)
    total = count(db, stmt)
    found = list(db.execute(stmt.order_by(R.updated_at.desc(), R.id.desc()).offset(p.offset).limit(p.limit)))
    return {**envelope(_out(db, found), total, p), "counts": counts, "can_send_email": can_send_email(db)}


def _counts(db: Session, stmt, stage) -> dict:
    by = dict(db.execute(stmt.with_only_columns(stage, func.count()).group_by(stage)).all())
    return {**{k: sum(by.get(s, 0) for s in v) for k, v in GROUPS.items()}, "all": sum(by.values()), "stages": by}


def one(db: Session, cu: CurrentUser, rid: int) -> dict:
    get(db, cu, rid)
    stmt, _ = _scoped(cu)
    out = _out(db, db.execute(stmt.where(R.id == rid)).all())[0]
    return {**out, "resume": resumes.resume_out(db, resume_of(db, db.get(R, rid)), skills=True), "can_send_email": can_send_email(db)}


def summary(db: Session, cu: CurrentUser) -> dict:
    """Figures for the HR dashboard: each one is a filtered list the page can open."""
    stmt, stage = _scoped(cu)
    c = _counts(db, stmt, stage)
    org = R.organization_id == cu.user.organization_id
    waiting = list(db.scalars(select(R).where(org, R.status.in_(EDITABLE + ("pending_approval",))).limit(1000)))
    incomplete = sum(any(p["kind"] == "missing" for p in v) for v in problems(db, waiting).values())
    unmatched = db.scalar(select(func.count()).select_from(ResumeSkill).join(Resume, Resume.id == ResumeSkill.resume_id).join(R, R.id == Resume.record_id)
                          .where(org, R.status != "rejected", ResumeSkill.status == "pending", ResumeSkill.skill_id.is_(None))) or 0
    s = c["stages"]
    funnel = [("Added", c["all"] - c["rejected"])]
    reached = c["all"] - c["rejected"]
    for label, before in (("Read and reviewed", ("draft", "uploaded", "processing", "failed", "review")), ("Approved", ("pending_approval",)),
                          ("Account created", ("approved", "account_failed")), ("Invitation sent", ("account_created", "invite_failed")),
                          ("Signed in", ("invited",)), ("Onboarding complete", ("active", "inactive"))):
        reached -= sum(s.get(x, 0) for x in before)
        funnel.append((label, reached))
    return {"counts": c, "incomplete": incomplete, "unmatched_skills": unmatched, "can_send_email": can_send_email(db),
            "in_progress": sum(c[k] for k in ("processing", "review", "approval", "creating", "failed", "invited")),
            "funnel": [{"step": k, "people": v} for k, v in funnel]}


# ------------------------------------------------------------------------------------- adding people

def _apply(db: Session, r: OnboardingRecord, data: dict) -> None:
    for model, field, label in ((Department, "department_id", "department"), (Designation, "designation_id", "designation"), (User, "manager_id", "manager")):
        if data.get(field) and db.get(model, data[field]) is None:
            raise HTTPException(422, f"Unknown {label}")
    if data.get("email"):
        try:
            data["email"] = _email(data["email"])
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    for k, v in data.items():
        setattr(r, k, v)


def create(db: Session, cu: CurrentUser, body: RecordIn) -> dict:
    data = body.model_dump()
    r = R(organization_id=cu.user.organization_id, status="draft", created_by=cu.id)
    _apply(db, r, data)
    twin = db.scalar(select(R).where(R.organization_id == r.organization_id, R.status.in_(OPEN), R.email == r.email)) if r.email else None
    if twin is not None:
        raise HTTPException(409, f"There is already an onboarding record for {r.email}. Open it instead of adding a second one.")
    db.add(r)
    db.flush()
    audit(db, cu.id, "onboarding.create", "onboarding_record", r.id, new={"has_email": bool(r.email), "department_id": r.department_id})
    db.commit()
    return one(db, cu, r.id)


def edit(db: Session, cu: CurrentUser, rid: int, body: RecordIn) -> dict:
    r = get(db, cu, rid)
    if r.status not in EDITABLE:
        raise HTTPException(409, "These details can only be changed before approval. Send the record back first, or edit the employee instead.")
    data = body.model_dump(exclude_unset=True)
    old = {k: getattr(r, k) for k in data}
    _apply(db, r, data)
    if r.status == "failed" and r.full_name and r.email:
        r.status, r.error = "review", None  # the details were typed in: the unreadable file no longer holds the person up
    audit(db, cu.id, "onboarding.edit", "onboarding_record", r.id, new={"changed": sorted(k for k in data if old[k] != data[k])})
    db.commit()
    return one(db, cu, r.id)


def bulk_edit(db: Session, cu: CurrentUser, body: BulkEditIn) -> dict:
    data = body.model_dump(exclude_unset=True, exclude={"ids"})
    if not data:
        raise HTTPException(422, "Choose what to change")
    changed, skipped = 0, []
    for rid in dict.fromkeys(body.ids):
        r = get(db, cu, rid)
        if r.status not in EDITABLE:
            skipped.append({"id": rid, "name": r.full_name or r.email, "reason": "Already sent for approval"})
            continue
        _apply(db, r, dict(data))
        changed += 1
    audit(db, cu.id, "onboarding.bulk_edit", "onboarding_record", None, new={"people": changed, **{k: str(v) for k, v in data.items()}})
    db.commit()
    return {"changed": changed, "skipped": skipped}


def delete(db: Session, cu: CurrentUser, rid: int) -> dict:
    """Remove a record that never became an account, together with its resume."""
    r = get(db, cu, rid)
    if r.user_id or r.status in ("approved", "account_created"):
        raise HTTPException(409, "This person already has an account. Deactivate the employee instead.")
    for f in list(db.scalars(select(Resume).where(Resume.record_id == r.id))):
        resumes.forget(db, f)
    db.flush()
    audit(db, cu.id, "onboarding.delete", "onboarding_record", r.id)
    db.delete(r)
    db.commit()
    return {"ok": True}


def upload(db: Session, cu: CurrentUser, files: list[tuple[str, bytes]], record_id: int | None) -> dict:
    """Resumes for new employees: each file becomes a record of its own, or belongs to `record_id`. One bad file never stops the
    others, and the same file is not taken twice."""
    results = []
    target = get(db, cu, record_id) if record_id else None
    if target is not None and (len(files) != 1 or target.status not in EDITABLE + ("account_created",)):
        raise HTTPException(409, "Add one resume to a record that is still being prepared")
    for name, data in files:
        twin = db.execute(select(Resume.record_id, R.full_name, R.status).join(R, R.id == Resume.record_id).where(
            Resume.organization_id == cu.user.organization_id, Resume.purpose == "employee", Resume.sha256 == resumes.digest(data),
            R.status != "rejected").limit(1)).first()
        if twin is not None:
            results.append({"filename": name, "result": "duplicate", "record_id": twin[0], "message": f"This file was already uploaded ({twin[1] or 'not read yet'})"})
            continue
        try:
            resumes.check_upload(name, data)
            if target is None:
                r = R(organization_id=cu.user.organization_id, status="uploaded", created_by=cu.id)
                db.add(r)
                db.flush()
            else:
                r = target
                for old in list(db.scalars(select(Resume).where(Resume.record_id == r.id))):  # the new file replaces the old one
                    resumes.forget(db, old)
                if r.status != "account_created":
                    r.status, r.error = "uploaded", None
            resumes.store(db, cu, "employee", name, data, record_id=r.id)
            db.commit()
            results.append({"filename": name, "result": "uploaded", "record_id": r.id, "message": None})
        except HTTPException as e:
            db.rollback()
            results.append({"filename": name, "result": "refused", "record_id": None, "message": str(e.detail)})
    return {"files": results, **{k: sum(x["result"] == k for x in results) for k in ("uploaded", "duplicate", "refused")}}


COLUMNS = ("full_name", "email", "employee_code", "department", "designation", "phone", "manager_email", "joining_date", "resume_file")


def import_list(db: Session, cu: CurrentUser, filename: str, raw: bytes) -> dict:
    """An employee list (CSV or XLSX). A row that matches a record already here fills its empty fields; a row for someone who has
    an account is reported and left alone; anything incomplete is kept and marked, never dropped."""
    from datetime import date
    try:
        rows = parse_table(filename, raw)
    except Exception:  # noqa: BLE001 - any parser error means the same to the person
        raise HTTPException(422, "The list could not be read. Save it as CSV or XLSX with a header row.") from None
    if not rows:
        raise HTTPException(422, "The list has no rows")
    if len(rows) > IMPORT_MAX_ROWS:
        raise HTTPException(422, f"A list can have at most {IMPORT_MAX_ROWS} rows")
    if not {"full_name", "email"} & set(rows[0]):
        raise HTTPException(422, "The header row needs at least one of: full_name, email")

    def lookup(model):
        out = {}
        for x in db.scalars(select(model).where(model.is_active.is_(True))):
            out[x.name.casefold()] = x.id
            if x.code:
                out.setdefault(x.code.casefold(), x.id)
        return out
    depts, desigs = lookup(Department), lookup(Designation)
    results, seen = [], set()
    for n, row in enumerate(rows, start=2):
        v = {k: " ".join(str(row.get(k) or "").split()) for k in COLUMNS}
        notes, email = [], v["email"].lower()
        res = {"row": n, "name": v["full_name"] or email or None}
        if not v["full_name"] and not email:
            results.append({**res, "result": "failed", "message": "No name and no e-mail"})
            continue
        if email and not _valid(email):
            notes.append("the e-mail address is not valid")
            email = ""
        key = email or v["employee_code"].casefold()
        if key and key in seen:
            results.append({**res, "result": "duplicate", "message": "The same person is on an earlier row"})
            continue
        seen.add(key)
        hit = db.scalar(select(User.full_name).where(func.lower(User.email) == email)) if email else None
        hit = hit or (db.scalar(select(User.full_name).join(EmployeeProfile, EmployeeProfile.user_id == User.id)
                                .where(EmployeeProfile.employee_code == v["employee_code"])) if v["employee_code"] else None)
        if hit:
            results.append({**res, "result": "duplicate", "message": f"{hit} already has an account"})
            continue
        manager = db.scalar(select(User.id).where(func.lower(User.email) == v["manager_email"].lower())) if v["manager_email"] else None
        joined = None
        try:
            joined = date.fromisoformat(v["joining_date"][:10]) if v["joining_date"] else None
        except ValueError:
            notes.append("the joining date must be YYYY-MM-DD")
        data = {"full_name": v["full_name"][:200] or None, "email": email or None, "employee_code": v["employee_code"][:64] or None,
                "phone": v["phone"][:32] or None, "department_id": depts.get(v["department"].casefold()),
                "designation_id": desigs.get(v["designation"].casefold()), "manager_id": manager, "joining_date": joined}
        notes += [f"unknown {what} “{v[what]}”" for what, got in (("department", data["department_id"]), ("designation", data["designation_id"])) if v[what] and not got]
        if v["manager_email"] and not manager:
            notes.append(f"unknown manager “{v['manager_email']}”")
        r = _match(db, cu, email or None, data["employee_code"], v["resume_file"] or None)
        if r is not None:
            for k, value in data.items():
                if value is not None and getattr(r, k) is None:
                    setattr(r, k, value)
            kind = "matched"
        else:
            r = R(organization_id=cu.user.organization_id, status="draft", created_by=cu.id, **data)
            db.add(r)
            kind = "added"
        db.flush()
        missing = [p["message"] for p in problems(db, [r])[r.id]]
        results.append({**res, "result": "incomplete" if missing or notes else kind, "matched": kind == "matched", "record_id": r.id,
                        "message": "; ".join(notes + missing) or None})
    audit(db, cu.id, "onboarding.import", "onboarding_record", None, new={"rows": len(rows)})
    db.commit()
    return {"rows": results, **{k: sum(x["result"] == k for x in results) for k in ("added", "matched", "incomplete", "duplicate", "failed")}}


def _match(db: Session, cu: CurrentUser, email: str | None, code: str | None, file_name: str | None, not_id: int | None = None) -> OnboardingRecord | None:
    """The open record of the same person, by the identifiers the organisation chose. A name is never enough."""
    by = resumes.rules(db)["match_by"]
    base = select(R).where(R.organization_id == cu.user.organization_id, R.status.in_(EDITABLE + ("uploaded", "processing")))
    if not_id:
        base = base.where(R.id != not_id)
    if email and "email" in by and (r := db.scalar(base.where(R.email == email).limit(1))):
        return r
    if code and "employee_code" in by and (r := db.scalar(base.where(R.employee_code == code).limit(1))):
        return r
    if file_name and "file_name" in by:
        return db.scalar(base.join(Resume, Resume.record_id == R.id).where(func.lower(Resume.filename) == file_name.lower()).limit(1))
    return None


# ------------------------------------------------------------------------------------- after reading

def resume_read(db: Session, f: Resume) -> None:
    """The worker finished a file: fill in what is still empty, and hand it to the record it really belongs to."""
    r = db.get(R, f.record_id) if f.record_id else None
    if r is None or r.status == "account_created":  # a resume added to someone who already works here: skills only
        return
    if f.status == "failed":
        r.status, r.error = "failed", f.error
        return
    d = f.data or {}
    uploader = db.get(User, f.uploaded_by) if f.uploaded_by else None
    if uploader is not None and not (r.full_name or r.email or r.employee_code):  # came in as a bare file: does a list row wait for it?
        same = _match(db, current_user_for(db, uploader), d.get("email"), d.get("employee_code"), None, not_id=r.id)
        if same is not None and resume_of(db, same) is None:
            f.record_id = same.id
            db.flush()
            db.delete(r)
            r = same
    limits = {"full_name": 200, "email": 255, "phone": 32, "employee_code": 64}
    for k in resumes.FIELDS:
        if getattr(r, k) is None and d.get(k):
            setattr(r, k, d[k][:limits[k]])
    r.status, r.error = "review", None


def retry_reading(db: Session, cu: CurrentUser, rid: int) -> dict:
    r = get(db, cu, rid)
    f = resume_of(db, r)
    if f is None:
        raise HTTPException(409, "This record has no resume to read")
    if r.status not in EDITABLE + ("account_created",):
        raise HTTPException(409, "The resume can be read again only while the record is being prepared")
    resumes.again(db, cu, f)
    if r.status != "account_created":
        r.status, r.error = "uploaded", None
    db.commit()
    return one(db, cu, rid)


# ------------------------------------------------------------------------------------- approval

def submit(db: Session, cu: CurrentUser, ids: list[int]) -> dict:
    """Send people for approval. Incomplete or duplicate ones are refused with the reason; the others go through."""
    rows = [get(db, cu, i) for i in dict.fromkeys(ids)]
    issues = problems(db, rows)
    sent, refused = 0, []
    for r in rows:
        why = ("; ".join(p["message"] for p in issues[r.id]) if r.status in EDITABLE and issues[r.id]
               else None if r.status in ("draft", "review") else "The resume could not be read: fill in the details first" if r.status == "failed"
               else f"Already at “{STAGES[r.status]}”")
        if why:
            refused.append({"id": r.id, "name": r.full_name or r.email or "No name yet", "reason": why})
            continue
        r.status, r.submitted_by, r.note, sent = "pending_approval", cu.id, None, sent + 1
        audit(db, cu.id, "onboarding.submit", "onboarding_record", r.id)
    if sent:
        _tell_approvers(db, cu, sent)
    db.commit()
    return {"submitted": sent, "refused": refused}


def _tell_approvers(db: Session, cu: CurrentUser, n: int) -> None:
    from ...models import Permission, RolePermission, UserRole
    people = set(db.scalars(select(UserRole.user_id).join(RolePermission, RolePermission.role_id == UserRole.role_id)
                            .join(Permission, Permission.id == RolePermission.permission_id).join(User, User.id == UserRole.user_id)
                            .where(Permission.code == APPROVE, User.status == "active")))
    stamp = int(clock.now().timestamp())
    for uid in people - {cu.id}:
        notify(db, uid, "account", f"{n} new {'employee needs' if n == 1 else 'employees need'} approval", f"Sent by {cu.user.full_name}.",
               link="/admin/onboarding?group=approval", dedupe_key=f"onboarding:submit:{cu.id}:{stamp}:{uid}")


def approve(db: Session, cu: CurrentUser, ids: list[int]) -> dict:
    """Approve people. Their accounts are made straight away (a few now, the rest by the worker) unless that is switched off."""
    rows = [get(db, cu, i) for i in dict.fromkeys(ids)]
    issues, rule = problems(db, rows), resumes.rules(db)
    approved, refused = [], []
    for r in rows:
        why = (f"This record is at “{STAGES[r.status]}”, not waiting for approval" if r.status != "pending_approval"
               else "; ".join(p["message"] for p in issues[r.id]) if issues[r.id]
               else "Somebody other than the person who sent it must approve" if rule["second_person"] and r.submitted_by == cu.id else None)
        # The condition in the update, not the check above, decides when two people press Approve together.
        if why is None and not db.execute(update(R).where(R.id == r.id, R.status == "pending_approval").values(
                status="approved", approved_by=cu.id, approved_at=clock.now(), error=None).execution_options(synchronize_session=False)).rowcount:
            why = "Someone else has just decided this one"
        if why:
            refused.append({"id": r.id, "name": r.full_name or r.email, "reason": why})
            continue
        approved.append(r.id)
        audit(db, cu.id, "onboarding.approve", "onboarding_record", r.id)
    db.commit()
    created = sum(make_account(db, rid) for rid in approved[:INLINE]) if rule["create_accounts"] else 0
    db.expire_all()
    failed = [{"id": r.id, "name": r.full_name, "reason": r.error} for r in (db.get(R, i) for i in approved) if r.error]
    return {"approved": len(approved), "accounts_created": created, "waiting": len(approved) - created - len(failed), "failed": failed,
            "refused": refused, "can_send_email": can_send_email(db)}


def send_back(db: Session, cu: CurrentUser, rid: int, reason: str, reject: bool = False) -> dict:
    r = get(db, cu, rid)
    if r.status not in ("pending_approval",) + (EDITABLE if reject else ("approved",)) or r.user_id:
        raise HTTPException(409, f"This record is at “{STAGES[r.status]}” and cannot be {'rejected' if reject else 'sent back'}")
    r.status, r.note, r.error, r.approved_by, r.approved_at = "rejected" if reject else "review", reason.strip(), None, None, None
    audit(db, cu.id, "onboarding.reject" if reject else "onboarding.send_back", "onboarding_record", r.id, new={"reason": r.note})
    if r.submitted_by and r.submitted_by != cu.id:
        notify(db, r.submitted_by, "account", f"{r.full_name or 'A new employee'} was {'not approved' if reject else 'sent back for changes'}", r.note,
               link="/admin/onboarding?group=review", dedupe_key=f"onboarding:back:{r.id}:{int(clock.now().timestamp())}")
    db.commit()
    return one(db, cu, rid)


def make_account(db: Session, rid: int) -> bool:
    """Create the approved person's account with a temporary password and queue the e-mail that carries it, all or nothing.
    The row is locked and checked first, so a second click or a second worker never makes a second account. Commits."""
    r = db.scalar(select(R).where(R.id == rid).with_for_update(skip_locked=True).execution_options(populate_existing=True))
    if r is None or r.status != "approved":
        db.rollback()
        return False
    try:
        if r.user_id is not None:  # the person enrolled themselves while HR prepared the record: approve that account
            from ...models import RegistrationRequest
            from ..auth.service import approve_registration
            req = db.scalar(select(RegistrationRequest).where(RegistrationRequest.user_id == r.user_id, RegistrationRequest.status.in_(RegistrationRequest.OPEN)).order_by(
                RegistrationRequest.id.desc()).limit(1))
            if req is not None:
                approve_registration(db, req, r.approved_by, r.department_id, r.designation_id, r.manager_id)
            r.status, r.error, r.activated_at = "account_created", None, clock.now()
            db.commit()
            return True
        approver = db.get(User, r.approved_by) if r.approved_by else None
        if approver is None or approver.status != "active":
            raise HTTPException(409, "The person who approved this no longer has an account: approve it again")
        with db.begin_nested():
            u = create_employee(db, current_user_for(db, approver), EmployeeIn(
                full_name=r.full_name or "", email=r.email or "", employee_code=r.employee_code, department_id=r.department_id, designation_id=r.designation_id,
                manager_id=r.manager_id, joining_date=r.joining_date, phone=r.phone, temp_password=new_password()))
        r.user_id, r.status, r.error, r.activated_at = u.id, "account_created", None, clock.now()
        db.commit()
        return True
    except HTTPException as e:
        message = str(e.detail)
    except Exception:  # noqa: BLE001 - recorded on the person; the others carry on
        log.exception("account for onboarding record %s failed", rid)
        message = "The account could not be created. Try again; if it keeps failing, ask your administrator to check the server log."
    db.rollback()
    r = db.get(R, rid)
    r.error = message
    if r.approved_by:
        notify(db, r.approved_by, "account", f"No account yet for {r.full_name}", message, link="/admin/onboarding?group=failed",
               dedupe_key=f"onboarding:failed:{rid}:{int(clock.now().timestamp())}")
    db.commit()
    return False


def make_accounts(db: Session) -> int:
    """Worker job: accounts for approved people. One that failed waits for a person to press Try again."""
    if not resumes.rules(db)["create_accounts"]:
        return 0
    ids = list(db.scalars(select(R.id).where(R.status == "approved", R.error.is_(None)).order_by(R.approved_at, R.id).limit(TURN)))
    return sum(make_account(db, i) for i in ids)


def retry_account(db: Session, cu: CurrentUser, rid: int) -> dict:
    """Create the account of an approved person now: after a failure, or because it is not done automatically."""
    r = get(db, cu, rid)
    if r.status != "approved":
        raise HTTPException(409, "Only an approved person without an account can be tried again")
    r.error, r.approved_by = None, cu.id
    audit(db, cu.id, "onboarding.retry_account", "onboarding_record", r.id)
    db.commit()
    if not make_account(db, rid):
        db.expire_all()
        raise HTTPException(409, get(db, cu, rid).error or "The account is being created")
    return one(db, cu, rid)


def resend(db: Session, cu: CurrentUser, rid: int, ip: str | None) -> dict:
    """A new temporary password for the account that already exists, sent to the person. The old one stops working."""
    r = get(db, cu, rid)
    u = db.get(User, r.user_id) if r.user_id else None
    if u is None or r.status != "account_created":
        raise HTTPException(409, "There is no account to invite yet")
    if u.status not in ("active", "invited"):
        raise HTTPException(409, "This account is not active")
    if u.last_login_at is not None and not u.must_change_password:
        raise HTTPException(409, "This person has already signed in and chosen a password. They can use “Forgot password” if they need to.")
    for job in db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id == u.id, EmailNotificationJob.template_code == TEMPLATE_CODE,
                                                             EmailNotificationJob.status == "queued")):
        job.status, job.last_error = "cancelled", "Replaced by a newer invitation"
    apply_temp_password(db, u, new_password())
    audit(db, cu.id, "onboarding.resend", "user", u.id, ip=ip)
    db.commit()
    return one(db, cu, rid)


def link_existing(db: Session, cu: CurrentUser, rid: int) -> dict:
    """The resume belongs to someone who already has an account: attach it to them instead of creating a second one."""
    r = get(db, cu, rid)
    if r.status not in EDITABLE:
        raise HTTPException(409, "This record can no longer be linked")
    uid = next((p["user_id"] for p in problems(db, [r])[r.id] if p.get("user_id")), None)
    u = db.get(User, uid) if uid else None
    if u is None or u.status in ("candidate", "deleted"):
        raise HTTPException(409, "No employee account has this e-mail or employee code")
    r.user_id, r.status, r.error, r.approved_by, r.approved_at = u.id, "account_created", None, cu.id, clock.now()
    r.full_name, r.email = u.full_name, u.email
    audit(db, cu.id, "onboarding.link", "user", u.id, new={"record_id": r.id})
    db.commit()
    return one(db, cu, rid)


# ------------------------------------------------------------------------------------- rules, skills by source, privacy

def rules_out(db: Session) -> dict:
    from ...integrations.ai import provider
    return {**resumes.rules(db), "ai_configured": provider.active() is not None, "can_send_email": can_send_email(db)}


def set_rules(db: Session, cu: CurrentUser, body: RulesIn) -> dict:
    new = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == resumes.SETTING))
    old = resumes.rules(db)
    if row is None:
        db.add(SystemSetting(key=resumes.SETTING, value={**old, **new}))
    else:
        row.value = {**old, **new}
    audit(db, cu.id, "onboarding.rules", "system_setting", resumes.SETTING, {k: old[k] for k in new}, new)
    db.commit()
    return rules_out(db)


def skill_sources(db: Session, user_id: int, evidence: bool = False) -> dict:
    """What is known about a person's skills, kept apart by who says so. The five lists are never added together."""
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))

    def needed(model, column, owner):
        if not owner:
            return []
        return [{"skill_id": i, "name": n, "level": lv} for i, n, lv in db.execute(
            select(Skill.id, Skill.name, model.required_level).join(model, model.skill_id == Skill.id).where(column == owner).order_by(Skill.name))]
    resume: dict = {}
    for x, name in db.execute(select(ResumeSkill, Skill.name).join(Resume, Resume.id == ResumeSkill.resume_id).join(R, R.id == Resume.record_id)
                              .outerjoin(Skill, Skill.id == ResumeSkill.skill_id).where(R.user_id == user_id, ResumeSkill.status != "rejected")
                              .order_by(Resume.id, ResumeSkill.id)):
        resume[(name or x.name).casefold()] = {"name": name or x.name, "skill_id": x.skill_id, "verified_by_hr": x.status == "approved", "level": x.level,
                                               "source": x.source, **({"evidence": x.evidence} if evidence else {})}
    return {"department": needed(DepartmentCompetency, DepartmentCompetency.department_id, prof.department_id if prof else None),
            "designation": needed(DesignationCompetency, DesignationCompetency.designation_id, prof.designation_id if prof else None),
            "resume": sorted(resume.values(), key=lambda s: (not s["verified_by_hr"], s["name"].casefold())),
            "declared": [{"name": n, "level": lv} for n, lv in db.execute(select(ExpertiseTopic.name, UserTopic.level).join(
                UserTopic, UserTopic.topic_id == ExpertiseTopic.id).where(UserTopic.user_id == user_id).order_by(ExpertiseTopic.name))],
            "assessed": [{"skill_id": i, "name": n, "level": lv, "at": iso(at)} for i, n, lv, at in db.execute(
                select(Skill.id, Skill.name, EmployeeSkillProfile.current_level, EmployeeSkillProfile.last_evaluated_at)
                .join(EmployeeSkillProfile, EmployeeSkillProfile.skill_id == Skill.id)
                .where(EmployeeSkillProfile.user_id == user_id, EmployeeSkillProfile.current_level.is_not(None)).order_by(Skill.name))]}


def approved_skills(db: Session, user_ids: list[int]) -> dict[int, set[int]]:
    """{user id: catalogue skills HR approved from their resume}."""
    out: dict[int, set[int]] = {}
    for uid, sid in db.execute(select(R.user_id, ResumeSkill.skill_id).join(Resume, Resume.record_id == R.id).join(ResumeSkill, ResumeSkill.resume_id == Resume.id)
                               .where(R.user_id.in_(user_ids), ResumeSkill.status == "approved", ResumeSkill.skill_id.is_not(None))):
        out.setdefault(uid, set()).add(sid)
    return out


def forget_person(db: Session, user_id: int) -> None:
    """A person is being deleted: their resume and onboarding details go with them."""
    for r in list(db.scalars(select(R).where(R.user_id == user_id))):
        for f in list(db.scalars(select(Resume).where(Resume.record_id == r.id))):
            resumes.forget(db, f)
        r.full_name = r.email = r.employee_code = r.phone = r.note = None
