"""Named campaigns for employee examinations: a name, who it is for, and the examinations made under it.

A campaign saves its audience so that the next examination can start from it. The audience is copied to each examination
when that is created; changing the campaign later never changes an examination that exists. (modules/campaigns is something
else: the progress of one large examination that the server is still making.)"""
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentRule, Attempt, EvaluationResult,
                       ExamCampaign, User)
from ...services.audit import audit
from ...utils import get_or_404, iso
from ..assessments.audience import AudienceIn, sitters


class CampaignIn(BaseModel):
    name: str = Field(max_length=150)
    description: str | None = Field(None, max_length=1000)
    audience: AudienceIn = Field(default_factory=AudienceIn)  # empty: chosen with each examination

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        if not v.strip():
            raise ValueError("Give the campaign a name")
        return v.strip()


class ArchiveIn(BaseModel):
    archived: bool


def _out(db: Session, rows: list[ExamCampaign]) -> list[dict]:
    ids = [c.id for c in rows] or [-1]
    exams = dict(db.execute(select(Assessment.exam_campaign_id, func.count()).where(
        Assessment.exam_campaign_id.in_(ids), Assessment.status != "deleted").group_by(Assessment.exam_campaign_id)).all())
    given: dict[int, dict[str, int]] = {}
    sessions = (select(Assessment.exam_campaign_id, AssessmentInstance.id).join(AssessmentInstance, AssessmentInstance.assessment_id == Assessment.id)
                .where(Assessment.exam_campaign_id.in_(ids), Assessment.status != "deleted", AssessmentInstance.status != "cancelled").subquery())
    for cid, status, n in db.execute(select(sessions.c.exam_campaign_id, AssessmentAssignment.status, func.count())
                                     .join(AssessmentAssignment, AssessmentAssignment.instance_id == sessions.c.id)
                                     .where(AssessmentAssignment.status != "cancelled").group_by(sessions.c.exam_campaign_id, AssessmentAssignment.status)):
        given.setdefault(cid, {})[status] = n
    marks = dict(db.execute(select(sessions.c.exam_campaign_id, func.avg(EvaluationResult.percentage)).join(Attempt, Attempt.instance_id == sessions.c.id)
                            .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id).group_by(sessions.c.exam_campaign_id)).all())
    who = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({c.created_by for c in rows} | {-1}))).all())
    return [{"id": c.id, "name": c.name, "description": c.description, "audience": AudienceIn(**(c.targets or {})).model_dump(),
             "people": len(sitters(db, c.targets)[0]) if c.targets else None, "archived": c.archived_at is not None,
             "exams": exams.get(c.id, 0), "assigned": sum(given.get(c.id, {}).values()), "completed": given.get(c.id, {}).get("completed", 0),
             "average_percent": round(float(marks[c.id]), 1) if marks.get(c.id) is not None else None,
             "created_by": who.get(c.created_by), "created_at": iso(c.created_at)} for c in rows]


def list_campaigns(db: Session, archived: bool) -> list[dict]:
    return _out(db, list(db.scalars(select(ExamCampaign).where(
        ExamCampaign.archived_at.is_not(None) if archived else ExamCampaign.archived_at.is_(None)).order_by(ExamCampaign.id.desc()).limit(200))))


def _store(db: Session, c: ExamCampaign, body: CampaignIn) -> None:
    taken = select(ExamCampaign.id).where(func.lower(ExamCampaign.name) == body.name.lower())
    if db.scalar(taken.where(ExamCampaign.id != c.id) if c.id else taken):
        raise HTTPException(409, "There is already a campaign with this name")
    c.name, c.description = body.name, (body.description or "").strip() or None
    c.targets = body.audience.targets() if body.audience.chosen() else {}


def create(db: Session, cu: CurrentUser, body: CampaignIn) -> dict:
    c = ExamCampaign(created_by=cu.id)
    _store(db, c, body)
    db.add(c)
    db.flush()
    audit(db, cu.id, "exam_campaign.create", "exam_campaign", c.id, new={"name": c.name, "targets": c.targets})
    db.commit()
    return _out(db, [c])[0]


def update(db: Session, cu: CurrentUser, cid: int, body: CampaignIn) -> dict:
    c = get_or_404(db, ExamCampaign, cid, "Campaign")
    old = {"name": c.name, "description": c.description, "targets": c.targets}
    _store(db, c, body)
    audit(db, cu.id, "exam_campaign.update", "exam_campaign", c.id, old, {"name": c.name, "description": c.description, "targets": c.targets})
    db.commit()
    return _out(db, [c])[0]


def set_archived(db: Session, cu: CurrentUser, cid: int, archived: bool) -> dict:
    """An archived campaign is no longer offered. Its examinations carry on as they are."""
    c = get_or_404(db, ExamCampaign, cid, "Campaign")
    c.archived_at = (c.archived_at or clock.now()) if archived else None
    audit(db, cu.id, "exam_campaign.archive" if archived else "exam_campaign.restore", "exam_campaign", c.id, new={"name": c.name})
    db.commit()
    return _out(db, [c])[0]


def delete(db: Session, cu: CurrentUser, cid: int) -> dict:
    c = get_or_404(db, ExamCampaign, cid, "Campaign")
    used = db.scalar(select(Assessment.id).where(Assessment.exam_campaign_id == cid).limit(1))
    if used or any((conf or {}).get("exam_campaign_id") == cid for conf in db.scalars(select(AssessmentRule.config))):
        raise HTTPException(409, "This campaign holds examinations, so it cannot be deleted. Archive it instead.")
    audit(db, cu.id, "exam_campaign.delete", "exam_campaign", c.id, {"name": c.name})
    db.delete(c)
    db.commit()
    return {"ok": True}


def ensure_exists(db: Session, cid: int | None) -> None:
    if cid is not None and db.get(ExamCampaign, cid) is None:
        raise HTTPException(422, "This campaign no longer exists. Choose another one.")
