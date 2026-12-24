"""Add, edit and remove the skills a department or a designation requires, one request at a time.

These work on the existing tables (department_competencies, designation_competencies): there is no second mapping.
Adding takes existing skills by id and new ones by name; a name that already exists (in any letter case) is reused,
never duplicated. A mapping that is already there is left as it is, so repeating a request changes nothing.
Removing a mapping never touches the skill itself."""
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.security import CurrentUser
from ...models import Department, DepartmentCompetency, Designation, DesignationCompetency, Skill, SkillCategory
from ...services.audit import audit
from ...utils import get_or_404

KINDS = {
    "department": (Department, DepartmentCompetency, "department_id", "Department"),
    "designation": (Designation, DesignationCompetency, "designation_id", "Designation"),
}


class SkillRef(BaseModel):
    skill_id: int | None = None
    name: str | None = Field(None, max_length=150)


class AddSkillsIn(BaseModel):
    skills: list[SkillRef] = Field(min_length=1, max_length=100)
    category_id: int | None = None  # for skills created by name
    required_level: int = Field(3, ge=1, le=5)
    weight: float = Field(1.0, gt=0, le=100)


class EditSkillIn(BaseModel):
    required_level: int | None = Field(None, ge=1, le=5)
    weight: float | None = Field(None, gt=0, le=100)


def _rows(db: Session, model, column: str, owner_id: int) -> list[dict]:
    names = dict(db.execute(select(Skill.id, Skill.name)).all())
    out = [{"skill_id": c.skill_id, "skill": names.get(c.skill_id), "required_level": c.required_level, "weight": c.weight}
           for c in db.scalars(select(model).where(getattr(model, column) == owner_id))]
    return sorted(out, key=lambda r: (r["skill"] or "").casefold())


def listed(db: Session, kind: str, owner_id: int) -> dict:
    owner_model, model, column, label = KINDS[kind]
    get_or_404(db, owner_model, owner_id, label)
    return {"competencies": _rows(db, model, column, owner_id)}


def add(db: Session, cu: CurrentUser, kind: str, owner_id: int, body: AddSkillsIn) -> dict:
    owner_model, model, column, label = KINDS[kind]
    owner = get_or_404(db, owner_model, owner_id, label)
    if body.category_id is not None:
        get_or_404(db, SkillCategory, body.category_id, "Skill category")
    wanted: list[Skill] = []
    created: list[str] = []
    for ref in body.skills:
        name = " ".join((ref.name or "").split())
        if ref.skill_id is None and not name:
            raise HTTPException(422, "Each skill needs an id or a name")
        if ref.skill_id is not None:
            skill = get_or_404(db, Skill, ref.skill_id, "Skill")
        else:
            skill = db.scalar(select(Skill).where(func.lower(Skill.name) == name.lower()))
            if skill is None:
                skill = Skill(name=name, category_id=body.category_id, default_required_level=body.required_level)
                db.add(skill)
                db.flush()
                created.append(name)
        if not skill.is_active:
            raise HTTPException(422, f"“{skill.name}” is inactive: activate it in the skill catalogue before requiring it")
        if skill.id not in {s.id for s in wanted}:
            wanted.append(skill)
    have = set(db.scalars(select(model.skill_id).where(getattr(model, column) == owner.id)))
    fresh = [s for s in wanted if s.id not in have]
    for s in fresh:
        db.add(model(**{column: owner.id}, skill_id=s.id, required_level=body.required_level, weight=body.weight))
    if fresh or created:
        audit(db, cu.id, f"skill_framework.{kind}.add", kind, owner.id,
              new={"skills": [s.name for s in fresh], "created": created, "required_level": body.required_level})
    db.commit()
    return {"added": len(fresh), "already": len(wanted) - len(fresh), "created": created,
            "competencies": _rows(db, model, column, owner.id)}


def _mapping(db: Session, kind: str, owner_id: int, skill_id: int):
    owner_model, model, column, label = KINDS[kind]
    get_or_404(db, owner_model, owner_id, label)
    row = db.scalar(select(model).where(getattr(model, column) == owner_id, model.skill_id == skill_id))
    if row is None:
        raise HTTPException(404, f"This {kind} does not require that skill")
    return row, model, column


def edit(db: Session, cu: CurrentUser, kind: str, owner_id: int, skill_id: int, body: EditSkillIn) -> dict:
    row, model, column = _mapping(db, kind, owner_id, skill_id)
    old = {"required_level": row.required_level, "weight": row.weight}
    if body.required_level is not None:
        row.required_level = body.required_level
    if body.weight is not None:
        row.weight = body.weight
    audit(db, cu.id, f"skill_framework.{kind}.edit", kind, owner_id, old,
          {"skill_id": skill_id, "required_level": row.required_level, "weight": row.weight})
    db.commit()
    return {"competencies": _rows(db, model, column, owner_id)}


def remove(db: Session, cu: CurrentUser, kind: str, owner_id: int, skill_id: int) -> dict:
    row, model, column = _mapping(db, kind, owner_id, skill_id)
    db.delete(row)  # the mapping only: the skill stays in the catalogue
    audit(db, cu.id, f"skill_framework.{kind}.remove", kind, owner_id, {"skill_id": skill_id})
    db.commit()
    return {"competencies": _rows(db, model, column, owner_id)}


def check_whole_list(db: Session, body) -> None:
    """The whole-list save (PUT …/competencies): refuse a skill listed twice instead of failing in the database."""
    ids = [c.skill_id for c in body]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Each skill can only appear once")
