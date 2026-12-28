"""Campaigns that group employee examinations."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_db, require
from . import service

router = APIRouter(prefix="/exam-campaigns", tags=["assessments"])
MANAGE = require("assessments.manage")


@router.get("")
def list_campaigns(archived: bool = False, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return service.list_campaigns(db, archived)


@router.post("", status_code=201)
def create(body: service.CampaignIn, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return service.create(db, cu, body)


@router.put("/{cid}")
def update(cid: int, body: service.CampaignIn, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Examinations that already exist keep the people they were made for."""
    return service.update(db, cu, cid, body)


@router.post("/{cid}/archive")
def archive(cid: int, body: service.ArchiveIn, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return service.set_archived(db, cu, cid, body.archived)


@router.delete("/{cid}")
def delete(cid: int, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    """Only a campaign without examinations can be deleted."""
    return service.delete(db, cu, cid)
