"""My Expertise: topics people work with. Services commit."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...core.permissions import ensure_can_manage_user, ensure_can_view_user
from ...schemas.common import OkResponse
from . import onboarding, service
from .schemas import AssignIn, CatalogueIn, TopicIn, TopicPatch, TopicsIn

router = APIRouter(tags=["expertise"])


@router.get("/me/expertise")
def my_topics(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.topics_of(db, cu.id)


@router.put("/me/expertise")
def set_my_topics(body: TopicsIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Replaces your own list. Needs no approval. Levels are your own word, never a verified skill."""
    return service.set_topics(db, cu, cu.id, body.topics, body.levels, body.details)


@router.get("/me/onboarding")
def my_onboarding(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """What the first sign-in form still needs from you, and the departments and designations to choose from."""
    return onboarding.state(db, cu)


@router.post("/me/onboarding")
def complete_onboarding(body: onboarding.OnboardingIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return onboarding.complete(db, cu, body)


@router.get("/expertise/suggestions")
def suggestions(q: str | None = None, user_id: int | None = None, department_id: int | None = None,
                designation_id: int | None = None, cu: CurrentUser = Depends(get_current_user),
                db: Session = Depends(get_db)):
    """Topics for the picker (for yourself, or for `user_id`): what the role requires, popular, department, recent and
    matching ones. `department_id` / `designation_id` are used where the profile has none yet (first sign-in)."""
    return service.suggestions(db, cu, q, user_id, department_id, designation_id)


@router.get("/employees/{user_id}/expertise")
def employee_topics(user_id: int, cu: CurrentUser = Depends(require("employees.view")), db: Session = Depends(get_db)):
    ensure_can_view_user(db, cu, user_id)
    return service.topics_of(db, user_id)


@router.put("/employees/{user_id}/expertise")
def set_employee_topics(user_id: int, body: TopicsIn, cu: CurrentUser = Depends(require("employees.manage")),
                        db: Session = Depends(get_db)):
    ensure_can_manage_user(db, cu, user_id, "employees.manage")
    return service.set_topics(db, cu, user_id, body.topics, body.levels, body.details)


@router.post("/expertise/assign")
def assign(body: AssignIn, cu: CurrentUser = Depends(require("employees.manage")), db: Session = Depends(get_db)):
    """Adds topics to the chosen people and/or everyone in a department. Assigns no examination."""
    return service.assign(db, cu, body)


@router.get("/expertise/topics")
def catalog(cu: CurrentUser = Depends(require("employees.view")), db: Session = Depends(get_db)):
    """Every topic with how many people list it."""
    return service.catalog(db)


@router.post("/expertise/topics", status_code=201)
def add_suggestion(body: TopicIn, cu: CurrentUser = Depends(require("employees.manage")), db: Session = Depends(get_db)):
    return service.add_suggestion(db, cu, body.name)


@router.patch("/expertise/topics/{topic_id}")
def set_suggested(topic_id: int, body: TopicPatch, cu: CurrentUser = Depends(require("employees.manage")),
                  db: Session = Depends(get_db)):
    return service.set_suggested(db, cu, topic_id, body.suggested)


@router.delete("/expertise/topics/{topic_id}", response_model=OkResponse)
def remove_topic(topic_id: int, cu: CurrentUser = Depends(require("employees.manage")), db: Session = Depends(get_db)):
    return service.remove_topic(db, cu, topic_id)


@router.get("/expertise/new-skills")
def new_skills(cu: CurrentUser = Depends(require("skills.manage", "employees.manage")), db: Session = Depends(get_db)):
    """Skills employees declared that are not in the catalogue yet."""
    return service.not_in_catalogue(db)


@router.post("/expertise/topics/{topic_id}/catalogue", response_model=OkResponse)
def to_catalogue(topic_id: int, body: CatalogueIn, cu: CurrentUser = Depends(require("skills.manage", "employees.manage")), db: Session = Depends(get_db)):
    return service.to_catalogue(db, cu, topic_id, body.skill_id)


@router.post("/expertise/topics/{topic_id}/keep-out", response_model=OkResponse)
def keep_out(topic_id: int, cu: CurrentUser = Depends(require("skills.manage", "employees.manage")), db: Session = Depends(get_db)):
    return service.keep_out(db, cu, topic_id)


@router.get("/expertise/people")
def people(topics: str = "", cu: CurrentUser = Depends(require("employees.view")), db: Session = Depends(get_db)):
    """People who list any of the comma-separated topics, most matches first."""
    return service.people_with(db, cu, topics.split(","))
