"""Everything a feature router needs from the core, in one import."""
from ..core.permissions import require
from ..core.security import CurrentUser, get_current_user
from ..database.session import get_db

__all__ = ["CurrentUser", "get_current_user", "get_db", "require"]
