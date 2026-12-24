"""Employees and self-registration approvals. Services commit."""
from datetime import date

from fastapi import APIRouter, Body, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...schemas.common import OkResponse
from ...utils import client_ip
from . import service
from .deletion import delete_employee
from .schemas import (ApproveIn, ApproveOut, AskIn, EmployeeIn, EmployeeOption, EmployeeOut, EmployeePage, EmployeeUpdate, MoveIn,
                      TempPasswordIn)

router = APIRouter(tags=["employees"])


@router.get("/employees", response_model=EmployeePage)
def list_employees(q: str | None = None, department_id: int | None = None, designation_id: int | None = None,
                   status: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1),
                   sort: str | None = None, manager_id: int | None = None, joined_from: date | None = None,
                   joined_to: date | None = None, topic_id: int | None = None, account: str | None = None,
                   cu: CurrentUser = Depends(require("employees.view")), db: Session = Depends(get_db)):
    """Paged directory within the caller's scope. `status` may be comma-separated; `sort` = name | email | status |
    code | joined | last_login | created | department | designation (prefix `-` for descending)."""
    return service.list_employees(db, cu, q, department_id, designation_id, status, page, page_size, sort,
                                  manager_id, joined_from, joined_to, topic_id, account)


@router.get("/employees/options", response_model=list[EmployeeOption])
def employee_options(can_sit: bool = False, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Light list for pickers (managers, mentors, assignees) within the caller's scope. `can_sit=true`: only people
    an examination can be given to."""
    return service.employee_options(db, cu, can_sit)


@router.get("/employees/import/template")
def import_template(cu: CurrentUser = Depends(require("employees.manage")), db: Session = Depends(get_db)):
    """CSV template for the bulk import (header + one example row)."""
    return Response(service.import_template(db), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="employee-import-template.csv"'})


@router.get("/employees/{user_id}", response_model=EmployeeOut)
def get_employee(user_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get_employee(db, cu, user_id)


@router.get("/employees/{user_id}/performance")
def employee_performance(user_id: int, cu: CurrentUser = Depends(require("reports.view", "employees.view")),
                         db: Session = Depends(get_db)):
    """One employee's marks, skills, modules, activity, feedback and (with integrity rights) flagged events."""
    from ..reports.profile import employee_performance as build
    return build(db, cu, user_id)


@router.post("/employees", status_code=201, response_model=EmployeeOut)
def create(body: EmployeeIn, request: Request, cu: CurrentUser = Depends(require("employees.manage")),
           db: Session = Depends(get_db)):
    return service.create(db, cu, body, client_ip(request))


@router.put("/employees/{user_id}", response_model=EmployeeOut)
def update_employee(user_id: int, body: EmployeeUpdate, cu: CurrentUser = Depends(require("employees.manage")),
                    db: Session = Depends(get_db)):
    return service.update_employee(db, cu, user_id, body)


@router.post("/employees/{user_id}/move/preview")
def move_preview(user_id: int, body: MoveIn, cu: CurrentUser = Depends(require("employees.manage")),
                 db: Session = Depends(get_db)):
    """What moving the employee to another department / designation / manager would change. Writes nothing."""
    return service.move_preview(db, cu, user_id, body)


@router.post("/employees/{user_id}/move")
def move_employee(user_id: int, body: MoveIn, request: Request, cu: CurrentUser = Depends(require("employees.manage")),
                  db: Session = Depends(get_db)):
    """Move the employee (audited as employee.move). Historical results and memberships are kept."""
    return service.move_employee(db, cu, user_id, body, client_ip(request))


@router.delete("/employees/{user_id}")
def delete_employee_route(user_id: int, request: Request, confirm_name: str = Body(..., embed=True),
                          cu: CurrentUser = Depends(require("employees.delete")), db: Session = Depends(get_db)):
    """Delete a person: the account is closed and personal data wiped; results and history stay, anonymised."""
    return delete_employee(db, cu, user_id, confirm_name, client_ip(request))


@router.get("/employees/{user_id}/temp-password")
def view_temp_password(user_id: int, request: Request, cu: CurrentUser = Depends(require("employees.manage")),
                       db: Session = Depends(get_db)):
    """The temporary password an administrator set, while the person has not chosen their own yet (audited)."""
    return service.view_temp_password(db, cu, user_id, client_ip(request))


@router.post("/employees/{user_id}/temp-password", response_model=EmployeeOut)
def set_temp_password(user_id: int, body: TempPasswordIn, request: Request,
                      cu: CurrentUser = Depends(require("employees.manage")), db: Session = Depends(get_db)):
    """Give the person a temporary password: they can sign in at once and must choose their own; it is e-mailed."""
    return service.set_temp_password(db, cu, user_id, body.temp_password, client_ip(request))


@router.post("/employees/{user_id}/{action}")
def employee_action(user_id: int, action: str, request: Request, cu: CurrentUser = Depends(require("employees.manage")),
                    db: Session = Depends(get_db)):
    return service.employee_action(db, cu, user_id, action, client_ip(request))


@router.put("/employees/{user_id}/roles")
def set_roles(user_id: int, codes: list[str], cu: CurrentUser = Depends(require("roles.manage")),
              db: Session = Depends(get_db)):
    return service.set_roles(db, cu, user_id, codes)


@router.post("/employees/import")
async def import_employees(file: UploadFile = File(...), dry_run: bool = True, send_invite: bool = True,
                           cu: CurrentUser = Depends(require("employees.manage")), db: Session = Depends(get_db)):
    """CSV/XLSX columns: full_name, email, employee_code, department, designation, manager_email, joining_date, roles.
    `dry_run=true` (default) validates every row and writes nothing; `dry_run=false` creates the valid rows."""
    raw = await file.read()
    return service.import_employees(db, cu, file.filename or "", raw, dry_run, send_invite)


@router.get("/registrations")
def list_registrations(status: str = "pending", q: str | None = None, department_id: int | None = None,
                       start: str | None = None, end: str | None = None, sort: str | None = None,
                       page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1),
                       cu: CurrentUser = Depends(require("registrations.approve")), db: Session = Depends(get_db)):
    """`status` = open (still to decide) | pending | under_review | more_info | approved | activated | rejected | all; `sort` = created | name | email | decided | status.
    Without `page` a capped array; with `page` the standard envelope."""
    return service.list_registrations(db, cu, status, q, department_id, start, end, sort, page, page_size)


@router.get("/registrations/counts")
def registration_counts(cu: CurrentUser = Depends(require("registrations.approve")), db: Session = Depends(get_db)):
    return service.registration_counts(db, cu)


@router.post("/registrations/{req_id}/review", response_model=OkResponse)
def start_review(req_id: int, cu: CurrentUser = Depends(require("registrations.approve")), db: Session = Depends(get_db)):
    return service.start_review(db, cu, req_id)


@router.post("/registrations/{req_id}/ask", response_model=OkResponse)
def ask_more(req_id: int, body: AskIn, cu: CurrentUser = Depends(require("registrations.approve")), db: Session = Depends(get_db)):
    return service.ask_more(db, cu, req_id, body.note)


@router.post("/registrations/{req_id}/approve", response_model=ApproveOut)
def approve(req_id: int, body: ApproveIn, cu: CurrentUser = Depends(require("registrations.approve")),
            db: Session = Depends(get_db)):
    return service.approve(db, cu, req_id, body)


@router.post("/registrations/{req_id}/reject", response_model=OkResponse)
def reject(req_id: int, body: ApproveIn, cu: CurrentUser = Depends(require("registrations.approve")),
           db: Session = Depends(get_db)):
    return service.reject(db, cu, req_id, body)
