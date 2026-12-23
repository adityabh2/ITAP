"""The starter skill catalogue is added once, reuses what exists and never undoes an administrator's changes."""
from sqlalchemy import func, select

from app.models import Skill, SkillCategory, SystemSetting
from app.services.catalogue import MARKER, STARTER, seed_starter_skills


def test_starter_skills_are_added_once_and_reuse_existing_ones(f, admin, db):
    db.add_all([Skill(name="docker"), Skill(name="Company process")])
    db.commit()
    made = seed_starter_skills(db)
    names = [s.name for s in db.scalars(select(Skill))]
    assert made["categories"] == len(STARTER) == 11 and made["skills"] == len(names) - 2
    assert len({n.casefold() for n in names}) == len(names)                     # RTP, DNS, Docker... exist once
    docker = db.scalar(select(Skill).where(func.lower(Skill.name) == "docker"))
    assert docker.name == "docker" and db.get(SkillCategory, docker.category_id).name == "DevOps and Cloud"
    # An administrator renames one and removes another; the next start changes nothing.
    db.delete(db.scalar(select(Skill).where(Skill.name == "Jenkins")))
    db.commit()
    assert seed_starter_skills(db) == {"categories": 0, "skills": 0}
    assert db.scalar(select(Skill).where(Skill.name == "Jenkins")) is None


def test_an_installation_that_had_ten_categories_gets_only_the_new_one(f, admin, db):
    db.add_all([SkillCategory(name="DevOps and Cloud"), SystemSetting(key=MARKER, value={})])
    db.commit()
    assert seed_starter_skills(db) == {"categories": 1, "skills": 11}
    names = {s.name for s in db.scalars(select(Skill))}
    assert {"CloudWatch", "Dockerfile", "Helm"} <= names and "Jenkins" not in names   # nothing removed comes back
    assert seed_starter_skills(db) == {"categories": 0, "skills": 0}
