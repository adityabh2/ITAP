"""Organization profile & settings, roles & permissions, membership history. Services commit."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...schemas.common import OkResponse
from . import service, setup
from .schemas import OrgIn, SettingsIn

router = APIRouter(tags=["organization"])


@router.get("/organization")
def get_org(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get_org(db, cu)


@router.put("/organization")
def update_org(body: OrgIn, cu: CurrentUser = Depends(require("org.manage")), db: Session = Depends(get_db)):
    return service.update_org(db, cu, body)


@router.put("/organization/settings")
def update_settings(body: SettingsIn, cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    return service.update_settings(db, cu, body)


SETUP_PERMS = ("org.manage", "settings.manage", "departments.manage", "designations.manage", "employees.manage",
               "roles.manage")


@router.get("/organization/setup-status")
def setup_status(cu: CurrentUser = Depends(require(*SETUP_PERMS)), db: Session = Depends(get_db)):
    """Setup progress derived from the data (quick setup page and dashboard checklist): counts, steps done, warnings."""
    return setup.setup_status(db, cu)


@router.post("/organization/setup-complete")
def complete_setup(cu: CurrentUser = Depends(require("org.manage")), db: Session = Depends(get_db)):
    """Record that an administrator finished the quick setup (audited)."""
    return setup.complete_setup(db, cu)


@router.get("/organization/structure")
def org_structure(include_inactive: bool = False, cu: CurrentUser = Depends(require("employees.view")),
                  db: Session = Depends(get_db)):
    """Departments (nested by parent) with head, manager and members, within the caller's scope."""
    return setup.structure(db, cu, include_inactive)


ROLE_ADMIN = ("roles.manage", "settings.manage")


@router.get("/roles")
def list_roles(cu: CurrentUser = Depends(require(*ROLE_ADMIN)), db: Session = Depends(get_db)):
    """Roles with their permission mappings. Administrators only (roles.manage or settings.manage)."""
    return service.list_roles(db)


@router.get("/roles/options")
def role_options(cu: CurrentUser = Depends(require("employees.manage", *ROLE_ADMIN)), db: Session = Depends(get_db)):
    """Minimal role picker (id, code, name) for people who create employees or assign roles; no permissions."""
    return service.role_options(db)


@router.get("/roles/{role_id}")
def get_role(role_id: int, cu: CurrentUser = Depends(require(*ROLE_ADMIN)), db: Session = Depends(get_db)):
    return service.get_role(db, role_id)


@router.get("/permissions")
def list_permissions(cu: CurrentUser = Depends(require(*ROLE_ADMIN)), db: Session = Depends(get_db)):
    return service.list_permissions(db)


@router.put("/roles/{role_id}/permissions", response_model=OkResponse)
def set_role_permissions(role_id: int, codes: list[str], cu: CurrentUser = Depends(require("roles.manage")),
                         db: Session = Depends(get_db)):
    return service.set_role_permissions(db, cu, role_id, codes)


@router.get("/memberships/{user_id}")
def membership_history(user_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.membership_history(db, cu, user_id)
