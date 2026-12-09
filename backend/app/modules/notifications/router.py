"""In-app notifications for the signed-in user. Transactions are committed in the service."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db
from ...schemas.common import OkResponse
from . import service
from .schemas import NotificationList, NotificationPage

router = APIRouter(tags=["notifications"])


@router.get("/notifications", response_model=NotificationPage | NotificationList)
def my_notifications(unread_only: bool = False, limit: int = Query(50, le=200), page: int | None = Query(None, ge=1),
                     page_size: int | None = Query(None, ge=1, le=200), q: str | None = None,
                     category: str | None = None, start: str | None = None, end: str | None = None,
                     cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Without `page`: `{unread, items}` capped by `limit`. With `page`: the standard envelope plus `unread`."""
    return service.list_notifications(db, cu, unread_only, limit, page, page_size, q, category, start, end)


@router.post("/notifications/{nid}/read", response_model=OkResponse)
def mark_read(nid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.mark_read(db, cu, nid)


@router.post("/notifications/read-all", response_model=OkResponse)
def read_all(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.read_all(db, cu)
