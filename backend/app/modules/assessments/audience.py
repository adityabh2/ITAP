"""Who an examination is for: the one description of an audience, shared by the live checks and by creation.

Departments, designations and named people, or the whole organisation, minus the people left out. Anyone who can see
the answer keys (administrators and question managers) never sits an examination and is counted separately."""
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...services.scheduler import answer_key_holders, eligible_user_ids


class AudienceIn(BaseModel):
    department_ids: list[int] = []
    designation_ids: list[int] = []
    user_ids: list[int] = []
    all_employees: bool = False  # the whole organisation
    exclude_user_ids: list[int] = []  # people left out of an otherwise matching audience

    def chosen(self) -> bool:
        return bool(self.all_employees or self.department_ids or self.designation_ids or self.user_ids)

    def targets(self) -> dict:
        """The audience as stored on the examination."""
        t = {"department_ids": self.department_ids, "designation_ids": self.designation_ids, "user_ids": self.user_ids}
        if self.all_employees:
            t["all_employees"] = True
        if self.exclude_user_ids:
            t["exclude_user_ids"] = list(dict.fromkeys(self.exclude_user_ids))
        return t


def sitters(db: Session, targets: dict) -> tuple[list[int], int]:
    """(ids of the people who sit it, how many matching people are left out because they can see the answer keys)."""
    ids = eligible_user_ids(db, targets)
    holders = answer_key_holders(db, ids)
    return sorted(ids - holders), len(holders)
