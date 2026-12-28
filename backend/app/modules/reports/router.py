"""Dashboards and exportable reports (read-only)."""
from datetime import datetime

from fastapi import HTTPException, APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...utils.pagination import PageParams
from . import activity, analytics, centre, control, kpis, org_analytics, overview, personal, service
from .schemas import AssessmentDashboard, DepartmentDashboard, MyDashboard, OrgDashboard, PerformanceDashboard

router = APIRouter(tags=["reports"])


@router.get("/dashboard/organization", response_model=OrgDashboard)
def org_dashboard(department_id: int | None = None, designation_id: int | None = None, start: datetime | None = None,
                  end: datetime | None = None, cu: CurrentUser = Depends(require("reports.view", "employees.view")),
                  db: Session = Depends(get_db)):
    return service.org_dashboard(db, cu, department_id, designation_id, start, end)


@router.get("/dashboard/department/{dept_id}", response_model=DepartmentDashboard)
def dept_dashboard(dept_id: int, month: str | None = None, cu: CurrentUser = Depends(require("employees.view")),
                   db: Session = Depends(get_db)):
    return service.dept_dashboard(db, cu, dept_id, month)


@router.get("/dashboard/performance", response_model=PerformanceDashboard)
def performance_dashboard(cycle_id: int | None = None, department_id: int | None = None,
                          cu: CurrentUser = Depends(require("performance.review", "performance.approve", "performance.cycles",
                                                            "reports.view")),
                          db: Session = Depends(get_db)):
    return service.performance_dashboard(db, cu, cycle_id, department_id)


@router.get("/dashboard/assessments", response_model=AssessmentDashboard)
def assessment_dashboard(start: datetime | None = None, end: datetime | None = None, department_id: int | None = None,
                         cu: CurrentUser = Depends(require("assessments.manage", "assessments.results", "exams.review")),
                         db: Session = Depends(get_db)):
    return service.assessment_dashboard(db, cu, start, end, department_id)


@router.get("/dashboard/departments/comparison")
def department_comparison(start: datetime | None = None, end: datetime | None = None, department_id: int | None = None,
                          cu: CurrentUser = Depends(require("reports.view")), db: Session = Depends(get_db)):
    """Fair department comparison for the period (default: last 90 days). Response:
    {range, method, organization:{success_ratio_pct, by_difficulty_pct, employees}, departments:[{department_id,
    department, employees, participation_pct, assessments_completed, assessments_missed, average_assessment_pct,
    raw_pct, expected_pct, adjusted_pct, difficulty_mix, average_monthly_rating, strongest_skills, weakest_skills,
    skill_gap_distribution, improvement_trend, score_change, pending_assessments, training_requirements,
    open_development_activities, plans_awaiting_approval}]}. `method` explains the difficulty normalisation."""
    return analytics.department_comparison(db, cu, start, end, department_id)


@router.get("/dashboard/reviewer")
def reviewer_dashboard(cu: CurrentUser = Depends(require("exams.review", "questions.manage", "performance.review",
                                                         "performance.approve", "development.manage")),
                       db: Session = Depends(get_db)):
    """Work waiting for the caller as a reviewer, limited to their scope: {result_reviews, answer_key_disputes,
    question_reviews, proctoring_incidents, awaiting_review, awaiting_approval, plans_awaiting_approval, history,
    counts}."""
    return analytics.reviewer_dashboard(db, cu)


@router.get("/dashboard/me", response_model=MyDashboard)
def my_dashboard(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return {**service.my_dashboard(db, cu), **overview.my_insights(db, cu)}


# ---------------------------------------------------------------- my performance (employee dashboard)

@router.get("/my/performance/marks")
def my_marks(start: str | None = None, end: str | None = None, cu: CurrentUser = Depends(get_current_user),
             db: Session = Depends(get_db)):
    """One point per evaluated assessment whose result I may see: marks, maximum, %, pass mark."""
    return personal.marks(db, cu.id, start, end)


@router.get("/my/performance/skills")
def my_skills(start: str | None = None, end: str | None = None, cu: CurrentUser = Depends(get_current_user),
              db: Session = Depends(get_db)):
    return personal.skills(db, cu.id, start, end)


@router.get("/my/performance/monthly")
def my_monthly(months: int = Query(6, ge=1, le=24), cu: CurrentUser = Depends(get_current_user),
               db: Session = Depends(get_db)):
    return personal.monthly(db, cu.id, months)


@router.get("/my/performance/summary")
def my_summary(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return personal.summary(db, cu.id)


@router.get("/my/flags")
def my_flags(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Simple notices about events recorded during my assessments: count, review stage and outcome only."""
    return personal.flag_notices(db, cu.id)


@router.get("/my/activity")
def my_activity(kind: str | None = None, start: str | None = None, end: str | None = None,
                page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=100),
                cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """My recent activity (newest first, paged with has_more)."""
    return activity.my_activity(db, cu, kind, start, end, page, page_size)


@router.get("/dashboard/activity")
def org_activity(start: str | None = None, end: str | None = None, department_id: int | None = None,
                 designation_id: int | None = None, user_id: int | None = None, module_id: int | None = None,
                 assessment_id: int | None = None, kind: str | None = None,
                 page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=100),
                 cu: CurrentUser = Depends(require("reports.view", "employees.view", "integrity.view")),
                 db: Session = Depends(get_db)):
    """Organisation activity within the caller's scope, with the dashboard filters."""
    return activity.org_activity(db, cu, start, end, department_id, designation_id, user_id, module_id,
                                 assessment_id, kind, page, page_size)


@router.get("/dashboard/analytics")
def org_analytics_view(start: str | None = None, end: str | None = None, department_id: int | None = None,
                       designation_id: int | None = None, user_id: int | None = None, module_id: int | None = None,
                       assessment_id: int | None = None,
                       cu: CurrentUser = Depends(require("reports.view", "employees.view", "assessments.manage")),
                       db: Session = Depends(get_db)):
    """Everything the admin dashboard draws, for one set of filters, within the caller's scope."""
    return org_analytics.analytics(db, cu, start, end, department_id, designation_id, user_id, module_id,
                                   assessment_id)


@router.get("/dashboard/overview")
def dashboard_overview(cu: CurrentUser = Depends(require("reports.view", "employees.view", "assessments.manage",
                                                         "assessments.results")),
                       db: Session = Depends(get_db)):
    """What needs attention now, limited to the caller's scope: {scope: organization|team, attention:[{key, severity,
    title, detail, count, link}], sessions:{running, upcoming}, allocation_shortages, failing_validation, automation,
    email, reviews, people_attention, improving, skill_gaps, departments_with_gaps}. Sections the caller may not see
    are null; organization-wide queues (automation, e-mail) are shown to organization-wide callers only."""
    return overview.overview(db, cu)


HOME_SECTIONS = {  # section -> the permissions its own endpoint accepts
    "overview": ("reports.view", "employees.view", "assessments.manage", "assessments.results"),
    "analytics": ("reports.view", "employees.view", "assessments.manage"),
    "activity": ("reports.view", "employees.view", "integrity.view"),
    "summary": centre.PERMS,
    "control": (control.PERM,),
}


@router.get("/dashboard/home")
def dashboard_home(start: str | None = None, end: str | None = None, department_id: int | None = None,
                   designation_id: int | None = None, user_id: int | None = None, module_id: int | None = None,
                   assessment_id: int | None = None, skill_id: int | None = None,
                   sections: str | None = Query(None, pattern=r"^[a-z,]+$"),
                   cu: CurrentUser = Depends(require("reports.view", "employees.view", "assessments.manage",
                                                     "assessments.results")),
                   db: Session = Depends(get_db)):
    """The admin dashboard's first screen in one request: {overview, analytics, activity, summary, control}, each exactly what
    its own endpoint returns for these filters (/dashboard/overview, /dashboard/analytics, /dashboard/activity with
    six items, /performance-centre/summary). A section the caller may not see is null, and so is one left out of
    `sections` (comma-separated; default: all), so a page asks only for what it draws."""
    wanted = set(sections.split(",")) if sections else set(HOME_SECTIONS)

    def section(name, build):
        if name not in wanted or not any(cu.has(p) for p in HOME_SECTIONS[name]):
            return None
        try:
            return build()
        except HTTPException as e:  # out of this caller's scope for that section only
            if e.status_code == 403:
                return None
            raise
    return {
        "overview": section("overview", lambda: overview.overview(db, cu)),
        "analytics": section("analytics", lambda: org_analytics.analytics(
            db, cu, start, end, department_id, designation_id, user_id, module_id, assessment_id)),
        "activity": section("activity", lambda: activity.org_activity(
            db, cu, start, end, department_id, designation_id, user_id, module_id, assessment_id, None, None, 6)),
        "control": section("control", lambda: control.control(db, cu, start, end, department_id)),
        "summary": section("summary", lambda: centre.summary(
            db, cu, start=start, end=end, department_id=department_id, user_id=user_id, module_id=module_id,
            assessment_id=assessment_id, designation_id=designation_id, skill_id=skill_id)),
    }


@router.get("/dashboard/kpis")
def dashboard_kpis(month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                   cu: CurrentUser = Depends(require("reports.view", "employees.view", "assessments.manage",
                                                     "assessments.results")),
                   db: Session = Depends(get_db)):
    """Home-page KPIs for the caller's people: six months ending with `month` (YYYY-MM, default current) —
    {month, months, headcount, new_people, deactivated, average_score, exams_completed (each {value, change_pct,
    series}), activity (30 days: completed, passed), outcome (30 days), completion (by month), completion_rate,
    upcoming (next 30 days)}."""
    return kpis.kpis(db, cu, month)


@router.get("/reports")
def list_reports(cu: CurrentUser = Depends(require("reports.view"))):
    return service.list_reports()


@router.get("/reports/{kind}")
def report(kind: str, format: str = Query("json", pattern="^(json|csv|xlsx|pdf)$"), department_id: int | None = None,
           designation_id: int | None = None, user_id: int | None = None, start: datetime | None = None,
           end: datetime | None = None, month: str | None = None, skill_id: int | None = None,
           module_id: int | None = None, assessment_id: int | None = None,
           cu: CurrentUser = Depends(require("reports.view")), db: Session = Depends(get_db)):
    """format=json returns {title, columns, rows, total}; csv/xlsx/pdf return a file. CSV exports above 5000 rows
    are streamed; PDF shows at most 5000 rows. GET /reports lists each report's supported filters."""
    out = service.report(db, cu, kind, format, department_id, designation_id, user_id, start, end, month,
                         skill_id, module_id, assessment_id)
    if isinstance(out, dict):
        return out
    data, media_type, filename = out
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    if not isinstance(data, (bytes, bytearray)):
        return StreamingResponse(data, media_type=media_type, headers=headers)
    return Response(data, media_type=media_type, headers=headers)


# ---------------------------------------------------------------- Employee Performance Centre (reports/centre.py)

CENTRE = require("reports.view", "assessments.results")
_CENTRE_CAP = 5000


def _centre_out(out: dict, fmt: str | None, make, name: str):
    if fmt != "csv":
        return out
    return Response(make(out), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="talvo-{name}.csv"'})


def _centre_page(page: int | None, page_size: int | None, fmt: str | None) -> PageParams:
    # An export carries every row that matches the filters, not one screen page.
    return PageParams(None if fmt == "csv" else page, page_size, _CENTRE_CAP)


@router.get("/dashboard/me/progress")
def my_progress(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """The caller's own examinations by state, with weekly and monthly averages of the results released to them."""
    return centre.my_progress(db, cu.id)


@router.get("/performance-centre/options")
def centre_options(cu: CurrentUser = Depends(CENTRE), db: Session = Depends(get_db)):
    """Modules and examinations assigned to the people in the caller's scope (filter lists)."""
    return centre.options(db, cu)


@router.get("/performance-centre/summary")
def centre_summary(start: str | None = None, end: str | None = None, department_id: int | None = None,
                   user_id: int | None = None, module_id: int | None = None, assessment_id: int | None = None,
                   designation_id: int | None = None, skill_id: int | None = None, cu: CurrentUser = Depends(CENTRE), db: Session = Depends(get_db)):
    """Dashboard figures for a period: KPIs with the period before, examination activity, score distribution,
    weekly and monthly trends, departments, best scores and (with integrity access) flagged activity."""
    return centre.summary(db, cu, start=start, end=end, department_id=department_id, user_id=user_id,
                          module_id=module_id, assessment_id=assessment_id, designation_id=designation_id, skill_id=skill_id)


@router.get("/performance-centre/employees")
def centre_employees(q: str | None = Query(None, max_length=100), department_id: int | None = None,
                     module_id: int | None = None, assessment_id: int | None = None, start: str | None = None,
                     end: str | None = None, designation_id: int | None = None, skill_id: int | None = None,
                     user_id: int | None = None,
                     status: str | None = Query(None, pattern="^(active|pending|attention|no_exams)$"),
                     min_score: float | None = Query(None, ge=0, le=100), max_score: float | None = Query(None, ge=0, le=100),
                     trend: str | None = Query(None, pattern="^(improving|declining|stable)$"), sort: str = "name",
                     order: str = Query("asc", pattern="^(asc|desc)$"), page: int | None = Query(None, ge=1),
                     page_size: int | None = Query(None, ge=1), format: str | None = Query(None, pattern="^(csv)$"),
                     cu: CurrentUser = Depends(CENTRE), db: Session = Depends(get_db)):
    """Every employee in scope with examination counts, latest and average scores, trend, verified skill level (set by a
    reviewer, never the person's own rating) and flags. With skill_id: people examined in it, scored on it alone."""
    out = centre.employees(db, cu, _centre_page(page, page_size, format), q=q, department_id=department_id,
                           module_id=module_id, assessment_id=assessment_id, start=start, end=end, status=status,
                           min_score=min_score, max_score=max_score, trend=trend, sort=sort, order=order,
                           designation_id=designation_id, skill_id=skill_id, user_id=user_id)
    return _centre_out(out, format, centre.employees_csv, "employee-performance")


@router.get("/performance-centre/weekly")
def centre_weekly(week: str | None = None, q: str | None = Query(None, max_length=100), department_id: int | None = None,
                  module_id: int | None = None, assessment_id: int | None = None, page: int | None = Query(None, ge=1),
                  page_size: int | None = Query(None, ge=1), format: str | None = Query(None, pattern="^(csv)$"),
                  cu: CurrentUser = Depends(CENTRE), db: Session = Depends(get_db)):
    """One week (any date inside it; default: the current week) for every employee in scope."""
    out = centre.weekly(db, cu, _centre_page(page, page_size, format), week=week, q=q, department_id=department_id,
                        module_id=module_id, assessment_id=assessment_id)
    return _centre_out(out, format, centre.weekly_csv, f"weekly-{out['week_start']}")


@router.get("/performance-centre/matrix")
def centre_matrix(granularity: str = "week", month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                  year: int | None = None, q: str | None = Query(None, max_length=100), department_id: int | None = None,
                  module_id: int | None = None, assessment_id: int | None = None, page: int | None = Query(None, ge=1),
                  page_size: int | None = Query(None, ge=1), format: str | None = Query(None, pattern="^(csv)$"),
                  cu: CurrentUser = Depends(CENTRE), db: Session = Depends(get_db)):
    """Employees x periods: weeks of a month, months of a year or quarters of a year, with the period average."""
    out = centre.matrix(db, cu, _centre_page(page, page_size, format), granularity=granularity, month=month, year=year,
                        q=q, department_id=department_id, module_id=module_id, assessment_id=assessment_id)
    return _centre_out(out, format, centre.matrix_csv, f"score-matrix-{granularity}")


@router.get("/performance-centre/employees/{user_id}")
def centre_employee(user_id: int, page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1),
                    format: str | None = Query(None, pattern="^(csv)$"), cu: CurrentUser = Depends(CENTRE),
                    db: Session = Depends(get_db)):
    """One employee: summary, 12 weeks, 12 months, module-wise averages and the complete examination history."""
    out = centre.employee(db, cu, user_id, _centre_page(page, page_size, format))
    return _centre_out(out, format, centre.history_csv, f"examination-history-{user_id}")
