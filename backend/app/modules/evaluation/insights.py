"""What a result means for the person: strong and weak skills, change since their previous attempt at the same
assessment, and module topics worth revisiting (topics mapped to their weak skills). No AI; derived from the score."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AssessmentInstance, Attempt, EvaluationResult, Skill, WorkModule
from ...utils import iso

STRONG_AT = 75.0  # skill percentage at or above: a strong area
WEAK_BELOW = 50.0  # below: a weak area


def _skill_names(db: Session, ids: list[int]) -> dict[int, str]:
    return dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(ids or [-1]))).all())


def insights(db: Session, att: Attempt, res: EvaluationResult, for_employee: bool = False) -> dict:
    per = {int(k): v.get("percentage") for k, v in (res.per_skill or {}).items() if str(k).isdigit()}
    names = _skill_names(db, list(per))
    strong = sorted(names[k] for k, p in per.items() if p is not None and p >= STRONG_AT and k in names)
    weak_ids = [k for k, p in per.items() if p is not None and p < WEAK_BELOW and k in names]
    inst = db.get(AssessmentInstance, att.instance_id)
    candidates = db.execute(
        select(EvaluationResult.percentage, Attempt.submitted_at, Attempt, AssessmentInstance)
        .join(Attempt, Attempt.id == EvaluationResult.attempt_id)
        .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
        .where(Attempt.user_id == att.user_id, AssessmentInstance.assessment_id == inst.assessment_id,
               Attempt.id != att.id, Attempt.submitted_at.is_not(None),
               (Attempt.submitted_at < att.submitted_at) | ((Attempt.submitted_at == att.submitted_at)
                                                            & (Attempt.id < att.id))
               if att.submitted_at else Attempt.id < att.id)
        .order_by(Attempt.submitted_at.desc(), Attempt.id.desc()).limit(50))
    from .service import result_visible
    # The employee only ever sees a previous score that is itself visible to them.
    prev = next((c for c in candidates if not for_employee or result_visible(c[2], c[3])), None)
    return {"strong_areas": strong, "weak_areas": sorted(names[k] for k in weak_ids),
            "previous": {"percent": prev[0], "at": iso(prev[1])} if prev else None,
            "recommended_topics": recommended_topics(db, att.user_id, set(weak_ids))}


def recommended_topics(db: Session, user_id: int, weak_skill_ids: set[int]) -> list[dict]:
    """Topics, in modules this person can read (owns or is assigned, active), whose mapped skills include a weak one."""
    if not weak_skill_ids:
        return []
    from ..learning_modules.learning import assigned_module_ids
    ids = assigned_module_ids(db, user_id)
    out = []
    for m in db.scalars(select(WorkModule).where(WorkModule.status == "active",
                                                 (WorkModule.user_id == user_id) | WorkModule.id.in_(ids or [-1]))
                        .order_by(WorkModule.name, WorkModule.id)):
        for topic in m.topics or []:
            if weak_skill_ids & set((m.topic_skills or {}).get(topic) or []):
                out.append({"module_id": m.id, "module": m.name, "topic": topic})
    return out[:10]
