"""E-mail configuration and outbox, audit log, operations attention summary. Services commit their own work."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_db, require
from ...integrations.ai import usage as ai_usage_log
from . import ai_settings, automation, service
from .schemas import AttentionOut, EnabledIn, RetryIn, SmtpIn, TemplateIn, TestSendIn

router = APIRouter(tags=["system"])


@router.get("/email/settings")
def get_smtp(cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    return service.get_smtp(db)


@router.put("/email/settings")
def put_smtp(body: SmtpIn, cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    return service.put_smtp(db, cu, body)


@router.post("/email/test-connection")
def test_connection(cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    return service.test_connection(db)


@router.post("/email/test-send")
def test_send(body: TestSendIn, cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    return service.test_send(db, cu, body.to)


@router.get("/ai/settings")
def ai_key(cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    """Which AI is used and whether a key is saved here. The key itself is never returned."""
    return ai_settings.get(db)


@router.get("/ai/usage")
def ai_usage(cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    """The last 30 days per purpose: calls, failures, average time, tokens; and the last call and the last error."""
    return ai_usage_log.report(db)


@router.put("/ai/settings")
def save_ai_key(body: ai_settings.AiKeyIn, cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    """Save or replace the Gemini key. It is tried first; a key Google refuses is not saved."""
    return ai_settings.save(db, cu, body)


@router.post("/ai/settings/test")
def test_ai_key(cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    return ai_settings.test(db)


@router.delete("/ai/settings")
def remove_ai_key(cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    """Back to the server's own configuration."""
    return ai_settings.remove(db, cu)


@router.get("/email/templates")
def templates(cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    return service.list_templates(db)


@router.put("/email/templates/{tid}")
def update_template(tid: int, body: TemplateIn, cu: CurrentUser = Depends(require("email.manage")),
                    db: Session = Depends(get_db)):
    return service.update_template(db, cu, tid, body)


@router.get("/email/jobs")
def jobs(status: str | None = None, limit: int = Query(100, le=500), page: int | None = Query(None, ge=1),
         page_size: int | None = Query(None, ge=1, le=200), q: str | None = None, template: str | None = None,
         start: str | None = None, end: str | None = None, sort: str | None = None,
         cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    """E-mail outbox. `q` searches the recipient; `start`/`end` are inclusive creation dates (YYYY-MM-DD);
    `sort` = created | send_after | sent | to | template | status | attempts. Paged with `page`."""
    return service.list_jobs(db, status, limit, page, page_size, q, template, start, end, sort)


@router.get("/email/jobs/{jid}/logs")
def job_logs(jid: int, page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1),
             cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    """E-mail delivery history of one job. Paged with `page`."""
    return service.job_logs(db, jid, page, page_size)


@router.post("/email/jobs/{jid}/retry")
def retry(jid: int, cu: CurrentUser = Depends(require("email.manage")), db: Session = Depends(get_db)):
    return service.retry_job(db, cu, jid)


@router.get("/audit-logs")
def audit_logs(action: str | None = None, entity_type: str | None = None, actor_id: int | None = None,
               start: datetime | None = None, end: datetime | None = None, page: int = Query(1, ge=1),
               page_size: int | None = Query(None, ge=1), q: str | None = None, sort: str | None = None,
               cu: CurrentUser = Depends(require("audit.view")), db: Session = Depends(get_db)):
    """Always paged (standard envelope). `q` searches action, entity, IP and actor; `sort` = at | action | entity |
    actor (prefix `-` for descending, default `-at`)."""
    return service.audit_logs(db, action, entity_type, actor_id, start, end, page, page_size, q, sort)


@router.get("/system/attention", response_model=AttentionOut)
def system_attention(cu: CurrentUser = Depends(require("settings.manage", "email.manage", "audit.view")),
                     db: Session = Depends(get_db)):
    """What needs an operator's attention: worker health, failed jobs, e-mail backlog, pending approvals,
    unique-paper shortages, evaluation backlog, open review items and disputes."""
    return service.attention(db)


# ---------------------------------------------------------------- Automation Center

AUTOMATION_VIEW = ("settings.manage", "email.manage", "audit.view")


@router.get("/system/automation")
def automation_jobs(cu: CurrentUser = Depends(require(*AUTOMATION_VIEW)), db: Session = Depends(get_db)):
    """Every automated job: enabled, interval, last run/status/processed, next expected run, 24-hour counts, recent
    failures, a pending manual run request and whether failed items can be retried."""
    return automation.list_jobs(db)


@router.get("/system/automation/history")
def automation_history(job: str | None = None, status: str | None = None, trigger: str | None = None,
                       page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
                       start: str | None = None, end: str | None = None,
                       cu: CurrentUser = Depends(require(*AUTOMATION_VIEW)), db: Session = Depends(get_db)):
    """Logged job runs (runs that processed something, failures and manual runs), newest first, paged.
    `start`/`end` are inclusive dates (YYYY-MM-DD) on the run's start time."""
    return automation.history(db, job, status, trigger, page, page_size, start, end)


@router.post("/system/automation/jobs/{name}/run", status_code=202)
def automation_run(name: str, cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    """Queue a manual run; the worker (single runner, advisory lock) executes it on its next tick."""
    return automation.request_run(db, cu, name)


@router.post("/system/automation/jobs/{name}/enabled")
def automation_enabled(name: str, body: EnabledIn, cu: CurrentUser = Depends(require("settings.manage")),
                       db: Session = Depends(get_db)):
    """Pause or resume the job's schedule (manual runs still work)."""
    return automation.set_enabled(db, cu, name, body.enabled)


@router.post("/system/automation/jobs/{name}/retry")
def automation_retry(name: str, body: RetryIn | None = None,
                     cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    """Retry failed items: send_emails (failed e-mails), generate_module_questions (pending requests),
    run_schedules (unique-paper allocation shortages). Optional `ids` limit it to e-mail job / instance ids."""
    return automation.retry(db, cu, name, body.ids if body else None)
