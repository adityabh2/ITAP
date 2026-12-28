"""Assessments, schedules and sessions (instances). Services commit."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_db, require
from ...schemas.common import OkResponse
from . import adaptive, behavior, exam_creation, levels, service, templates
from .audience import AudienceIn
from .schemas import (AdaptiveApplyIn, AssessmentDetail, AssessmentIn, AssessmentOut, AssessmentPage, AssignIn, InstanceDetail,
                      InstanceOut, InstancePage, PublishNowIn, RescheduleIn, RetakeIn, RevokeIn, ScheduleIn)

router = APIRouter(tags=["assessments"])


@router.get("/assessments", response_model=AssessmentPage | list[AssessmentOut])
def list_assessments(status: str | None = None, templates: bool | None = None, q: str | None = None,
                     kind: str | None = None, department_id: int | None = None, mode: str | None = None,
                     sort: str | None = None, page: int | None = Query(None, ge=1),
                     page_size: int | None = Query(None, ge=1, le=200), internal: bool = False,
                     exam_campaign_id: int | None = None,
                     cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                     db: Session = Depends(get_db)):
    """Without `page`: up to 500 definitions (newest first). With `page`: {items, total, page, page_size, total_pages}.
    `status`/`kind` accept comma lists; `sort` is name | kind | status | created | updated (prefix `-` for descending).
    `internal=true` leaves out recruitment assessments."""
    return service.list_assessments(db, status, templates, q, kind, department_id, mode, sort, page, page_size, cu, internal, exam_campaign_id)


@router.get("/assessments/{aid}", response_model=AssessmentDetail)
def get_assessment(aid: int, cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                   db: Session = Depends(get_db)):
    return service.get_assessment(db, aid, cu)


@router.post("/assessments", status_code=201, response_model=AssessmentOut)
def create_assessment(body: AssessmentIn, cu: CurrentUser = Depends(require("assessments.manage")),
                      db: Session = Depends(get_db)):
    return service.create_assessment(db, cu, body)


@router.put("/assessments/{aid}", response_model=AssessmentOut)
def update_assessment(aid: int, body: AssessmentIn, cu: CurrentUser = Depends(require("assessments.manage")),
                      db: Session = Depends(get_db)):
    """Edits the draft definition only. Published versions (and their instances/attempts) are untouched until
    the next publish, which only affects instances generated afterwards."""
    return service.update_assessment(db, cu, aid, body)


@router.post("/assessments/{aid}/validate")
def validate_pool(aid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.validate_pool(db, aid)


@router.post("/assessments/audience-preview")
def audience_preview(body: dict, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    """Who an examination with these targets would reach: totals, breakdown, topics and incomplete profiles."""
    return service.audience_preview(db, body.get("targets") or {})


@router.post("/assessments/{aid}/publish", response_model=AssessmentOut)
def publish(aid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.publish(db, cu, aid)


MANAGE = require("assessments.manage")


@router.get("/assessment-templates")
def list_exam_templates(scope: str | None = Query(None, pattern="^(system|organization|personal|mine)$"),
                        category: str | None = None, q: str | None = Query(None, max_length=100), archived: bool = False,
                        cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """The template library: system, organisation and (your own) personal templates, filterable by scope, category
    and text. Each item: {key, scope, builtin, name, category, icon, description, version, customised, usage_count,
    questions, duration_minutes, pass_percentage, mode, difficulty, mix, qtypes, security{...}, skill_ids, ...}."""
    return templates.list_templates(db, cu, scope, category, q, archived)


@router.get("/assessment-templates/skill-pool")
def template_skill_pool(skill_ids: str = Query(..., pattern=r"^\d+(,\d+)*$"), qtypes: str | None = Query(None, max_length=80),
                        cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Approved questions per chosen skill and difficulty: [{skill_id, skill, by_difficulty, by_type, total}]."""
    return templates.skill_pool(db, [int(x) for x in skill_ids.split(",")], [t for t in (qtypes or "").split(",") if t])


@router.get("/assessment-templates/pool-questions")
def template_pool_questions(skill_ids: str = Query(..., pattern=r"^\d+(,\d+)*$"), qtypes: str | None = Query(None, max_length=80),
                            cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Up to 60 approved questions the exam can draw from (titles, type, difficulty, marks, skill; never answers)."""
    return templates.pool_questions(db, [int(x) for x in skill_ids.split(",")], [t for t in (qtypes or "").split(",") if t])


@router.get("/assessment-templates/module-skills")
def template_module_skills(module_ids: str = Query(..., pattern=r"^\d+(,\d+)*$"), cu: CurrentUser = Depends(MANAGE),
                           db: Session = Depends(get_db)):
    """The skill mapped to each chosen work module: [{module_id, module, skill_id}]."""
    return templates.module_skills(db, [int(x) for x in module_ids.split(",")])


@router.get("/assessment-templates/designation-profile")
def template_designation_profile(designation_ids: str = Query(..., pattern=r"^\d+(,\d+)*$"),
                                 skill_ids: str | None = Query(None, pattern=r"^\d+(,\d+)*$"),
                                 cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """{skills:[{id,name,required_level}], suggested_level, basis}: the level these designations suggest."""
    return levels.designation_profile(db, [int(x) for x in designation_ids.split(",")],
                                      [int(x) for x in skill_ids.split(",")] if skill_ids else None)


@router.post("/assessment-templates/precheck")
def template_precheck(body: exam_creation.PrecheckIn, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Can everyone get a paper? {ok, message, needed, eligible, excluded_seen, people, rows, advice, fixes}."""
    return exam_creation.run_precheck(db, cu, body)


@router.post("/assessment-templates/seen")
def template_seen(body: exam_creation.SeenIn, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """[{question_id, seen_by: [names≤5], count}]: who in this audience already received each question."""
    return exam_creation.seen(db, body)


@router.get("/assessment-templates/behavior")
def exam_behavior(cu: CurrentUser = Depends(MANAGE)):
    """The standard examination as defined in behavior.json: {schema_version, template, defaults, rules}."""
    return behavior.STANDARD.model_dump()


@router.get("/assessment-templates/audience")
def template_audience(department_ids: str | None = Query(None, pattern=r"^\d+(,\d+)*$"),
                      designation_ids: str | None = Query(None, pattern=r"^\d+(,\d+)*$"),
                      user_ids: str | None = Query(None, pattern=r"^\d+(,\d+)*$"),
                      cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """{people, excluded_answer_key_holders} for a choice of departments / designations / people."""
    ids = lambda v: [int(x) for x in v.split(",")] if v else []  # noqa: E731
    return exam_creation.audience_count(db, AudienceIn(
        department_ids=ids(department_ids), designation_ids=ids(designation_ids), user_ids=ids(user_ids)))


@router.post("/assessment-templates", status_code=201)
def new_template(body: templates.TemplateCreate, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Add an organisation or personal template, starting from a copy of `copy_from` (default: Custom Assessment)."""
    return templates.create_template(db, cu, body)


@router.get("/assessment-templates/{key}")
def get_exam_template(key: str, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return templates.get_template(db, cu, key)


@router.put("/assessment-templates/{key}")
def edit_template(key: str, body: templates.TemplateEdit, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Change a template (adds a version). Exams already created from it keep their own settings."""
    return templates.update_template(db, cu, key, body)


@router.post("/assessment-templates/{key}/duplicate", status_code=201)
def duplicate_template(key: str, body: templates.DuplicateIn, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return templates.duplicate_template(db, cu, key, body)


@router.delete("/assessment-templates/{key}")
def remove_template(key: str, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Delete a custom template (archived instead once exams were created from it). Built-in templates: 409."""
    return templates.delete_template(db, cu, key)


@router.post("/assessment-templates/{key}/unarchive")
def unarchive_template(key: str, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return templates.unarchive_template(db, cu, key)


@router.delete("/assessment-templates/{key}/customisation")
def reset_template(key: str, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Restore a built-in template to its shipped settings (a new version; exams are unaffected)."""
    return templates.restore_default(db, cu, key)


@router.get("/assessment-templates/{key}/versions")
def template_versions(key: str, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return templates.versions(db, cu, key)


@router.get("/assessment-templates/{key}/usage")
def template_usage(key: str, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Recent exams created from this template (with the template version each one used)."""
    return templates.usage(db, cu, key)


@router.post("/assessments/quick-create", status_code=201)
def quick_create(body: exam_creation.QuickCreateIn, cu: CurrentUser = Depends(require("assessments.manage")),
                 db: Session = Depends(get_db)):
    """Create, publish and schedule an exam from a built-in template in one step; questions are chosen from the
    approved bank for the chosen skills. 409 "Questions needed: ..." when the pool is too small (nothing is kept)."""
    return exam_creation.quick_create(db, cu, body)


@router.post("/instances/{iid}/start-now", response_model=InstanceOut)
def start_instance_now(iid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    """Open a scheduled session now, keeping its window length; employees see it and are notified immediately."""
    return exam_creation.start_now(db, cu, iid)


@router.get("/assessments/{aid}/delete-preview")
def delete_preview(aid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    """What deleting would do: {mode: remove|retire, attempts, in_progress, sessions, open_sessions}."""
    return service.delete_preview(db, aid)


@router.delete("/assessments/{aid}")
def delete_assessment(aid: int, confirm_name: str = Query(..., min_length=1, max_length=300),
                      cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    """Delete an exam (type its name in `confirm_name`). Removed for good when nobody attempted it; otherwise retired:
    hidden everywhere with open/future sessions cancelled while past results and evidence are kept. 409 while anyone
    is taking it."""
    return service.delete_assessment(db, cu, aid, confirm_name)


@router.post("/assessments/{aid}/archive", response_model=AssessmentOut)
def archive(aid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.archive(db, cu, aid)


@router.get("/assessments/{aid}/adaptive-plan")
def adaptive_plan(aid: int, user_id: int | None = None, lookback_days: int = Query(90, ge=1, le=730),
                  max_shift: int = Query(3, ge=0, le=50), weak_below: float = Query(adaptive.WEAK_BELOW, ge=0, le=100),
                  strong_from: float = Query(adaptive.STRONG_FROM, ge=0, le=100),
                  min_evidence: int = Query(adaptive.MIN_EVIDENCE, ge=1, le=1000),
                  cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                  db: Session = Depends(get_db)):
    """Weak/strong skills, topics and modules from recent results of the assessment's targets (or one targeted
    employee) and a recommended blueprint that shifts up to `max_shift` questions toward weak areas while keeping
    question count, difficulty mix and marks per paper equal for every employee. Read-only."""
    return adaptive.assessment_plan(db, cu, aid, user_id, lookback_days, max_shift, weak_below, strong_from, min_evidence)


@router.post("/assessments/{aid}/adaptive-plan/apply")
def adaptive_apply(aid: int, body: AdaptiveApplyIn, cu: CurrentUser = Depends(require("assessments.manage")),
                   db: Session = Depends(get_db)):
    """Apply a reviewed blueprint: saved to the definition and, for a published assessment, published as a new
    version (only future, unstarted sessions pick it up)."""
    return adaptive.apply_plan(db, cu, aid, body.blueprint, body.based_on_blueprint, body.note)


@router.get("/adaptive/employees/{user_id}")
def adaptive_employee(user_id: int, lookback_days: int = Query(90, ge=1, le=730),
                      weak_below: float = Query(adaptive.WEAK_BELOW, ge=0, le=100),
                      strong_from: float = Query(adaptive.STRONG_FROM, ge=0, le=100),
                      min_evidence: int = Query(adaptive.MIN_EVIDENCE, ge=1, le=1000),
                      cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                      db: Session = Depends(get_db)):
    """One employee's weak and strong skills, topics and modules (with evidence counts) from recent results."""
    return adaptive.employee_profile(db, cu, user_id, lookback_days, weak_below, strong_from, min_evidence)


@router.post("/assessments/{aid}/duplicate", status_code=201, response_model=AssessmentOut)
def duplicate(aid: int, as_template: bool = False, cu: CurrentUser = Depends(require("assessments.manage")),
              db: Session = Depends(get_db)):
    return service.duplicate(db, cu, aid, as_template)


@router.post("/assessments/{aid}/schedules", status_code=201)
def create_schedule(aid: int, body: ScheduleIn, cu: CurrentUser = Depends(require("assessments.manage")),
                    db: Session = Depends(get_db)):
    return service.create_schedule(db, cu, aid, body)


@router.put("/schedules/{sid}")
def update_schedule(sid: int, body: ScheduleIn, cu: CurrentUser = Depends(require("assessments.manage")),
                    db: Session = Depends(get_db)):
    """Changes apply to future, unstarted instances only."""
    return service.update_schedule(db, cu, sid, body)


@router.post("/schedules/{sid}/deactivate")
def deactivate_schedule(sid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.deactivate_schedule(db, cu, sid)


@router.get("/instances", response_model=InstancePage | list[InstanceOut])
def list_instances(start: datetime | None = None, end: datetime | None = None, assessment_id: int | None = None,
                   q: str | None = None, status: str | None = None, kind: str | None = None,
                   department_id: int | None = None, sort: str | None = None,
                   page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
                   cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                   db: Session = Depends(get_db)):
    """Without `page`: up to 1000 sessions. With `page`: {items, total, page, page_size, total_pages}.
    `sort`: opens_at (default) | closes_at | publish_at | status | assessment, `-` prefix for descending."""
    return service.list_instances(db, start, end, assessment_id, page, page_size, q, status, kind, department_id, sort,
                                  cu)


@router.get("/instances/{iid}", response_model=InstanceDetail)
def instance_detail(iid: int, cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                    db: Session = Depends(get_db)):
    return service.instance_detail(db, cu, iid)


@router.get("/instances/{iid}/assignments")
def list_assignments(iid: int, q: str | None = None, status: str | None = None, department_id: int | None = None,
                     designation_id: int | None = None, sort: str | None = None, page: int | None = Query(None, ge=1),
                     page_size: int | None = Query(None, ge=1, le=200),
                     cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                     db: Session = Depends(get_db)):
    """Assigned employees with their attempts and results (scoped). `sort`: employee | status | percentage."""
    return service.list_assignments(db, cu, iid, q, status, department_id, sort, page, page_size, designation_id)


@router.get("/instances/{iid}/export")
def export_session(iid: int, cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")), db: Session = Depends(get_db)):
    """Everyone assigned to one session as CSV: status, e-mail, attempts and scores (scoped like the page)."""
    from ..reports.centre import to_csv
    return Response(to_csv(*service.export_rows(db, cu, iid)), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="talvo-examination-{iid}.csv"'})


@router.post("/instances/{iid}/retry-emails")
def retry_emails(iid: int, cu: CurrentUser = Depends(require("assessments.manage", "recruitment.manage")), db: Session = Depends(get_db)):
    """Send this session's failed messages again."""
    return service.retry_emails(db, cu, iid)


@router.post("/instances/{iid}/remind")
def remind(iid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    """Remind everyone in this session who has not finished it."""
    return service.remind(db, cu, iid)


@router.post("/instances/{iid}/assign")
def add_people(iid: int, body: AssignIn, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.add_people(db, cu, iid, body.user_ids)


@router.post("/instances/{iid}/revoke")
def revoke_people(iid: int, body: RevokeIn, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    """Take this session back from several people at once: {revoked, skipped}. Whoever has started keeps their attempt."""
    return service.revoke_people(db, cu, iid, None if body.everyone else body.assignment_ids)


@router.post("/instances/{iid}/cancel", response_model=InstanceOut)
def cancel_instance(iid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.cancel_instance(db, cu, iid)


@router.post("/instances/{iid}/reschedule", response_model=InstanceOut)
def reschedule_instance(iid: int, body: RescheduleIn, cu: CurrentUser = Depends(require("assessments.manage")),
                        db: Session = Depends(get_db)):
    return service.reschedule_instance(db, cu, iid, body)


@router.post("/instances/{iid}/publish-now", response_model=InstanceOut)
def publish_instance_now(iid: int, body: PublishNowIn | None = None,
                         cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    """Make a scheduled session visible to its employees now (and notify them)."""
    return service.publish_now(db, cu, iid, body)


@router.post("/instances/{iid}/release-results", response_model=OkResponse)
def release_results(iid: int, cu: CurrentUser = Depends(require("assessments.manage")),
                    db: Session = Depends(get_db)):
    return service.release_results(db, cu, iid)


@router.post("/assignments/{asg_id}/grant-retake")
def grant_retake(asg_id: int, body: RetakeIn, cu: CurrentUser = Depends(require("assessments.manage")),
                 db: Session = Depends(get_db)):
    """Retakes always create a new attempt later; the original attempt is never modified."""
    return service.grant_retake(db, cu, asg_id, body)
