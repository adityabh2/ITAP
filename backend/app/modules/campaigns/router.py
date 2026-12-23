"""Progress of examinations being made for many people."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db
from . import service

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


@router.get("")
def recent(kind: str = Query(..., pattern="^(recruitment|internal)$"), cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.recent(db, cu, kind)


@router.get("/{campaign_id}")
def get(campaign_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get(db, cu, campaign_id)


@router.post("/{campaign_id}/retry")
def retry(campaign_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.retry(db, cu, campaign_id)


@router.post("/{campaign_id}/credentials")
def credentials(campaign_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Sign-in details that could not be e-mailed; answered once."""
    return {"credentials": service.take_secrets(db, cu, campaign_id)}
