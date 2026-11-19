"""Who may see, change and approve what. One place, so the rules read the same everywhere.

Roles
  admin    everything: users, master data, settings, approvals
  manager  Inventory Manager: everything an admin does except creating and managing user accounts; gives OIC/Users project access
  oic      OIC/User: sees, adds and edits items only in the projects they are assigned; every change waits for approval
  viewer   read-only
"""
from app.core.config import settings
from app.core.errors import ServiceError
from app.models import Item, User

ROLES = ("admin", "manager", "oic", "viewer")
APPROVERS = ("admin", "manager")


def writes_directly(user: User) -> bool:
    """True when the person's changes apply at once instead of waiting for approval."""
    return user.role == "admin" or (user.role == "manager" and not settings.managers_need_approval)


def needs_approval(user: User) -> bool:
    return user.role in ("manager", "oic") and not writes_directly(user)


def can_approve(user: User) -> bool:
    return user.role in APPROVERS


def assigned(user: User) -> set[str]:
    """The projects an OIC/User is assigned to (lowercase)."""
    return {p.strip().lower() for p in user.projects}


def _names(projects: object) -> list[str]:
    items = projects if isinstance(projects, (list, tuple, set)) else [projects]
    return [str(p).strip().lower() for p in items if p not in (None, "") and str(p).strip()]


def in_scope(user: User, projects: object) -> bool:
    """An OIC/User sees an item when at least one of its projects is theirs."""
    return user.role != "oic" or any(p in assigned(user) for p in _names(projects))


def require_project(user: User, projects: object) -> None:
    """An OIC/User may only put items into their own projects, and must name at least one (or they could not see the item afterwards)."""
    if user.role != "oic":
        return
    names = _names(projects)
    if not names or any(p not in assigned(user) for p in names):
        raise ServiceError(403, "OUT_OF_SCOPE", "Choose only projects you are assigned to (at least one). Request access to another project from the Inventory page.")


def can_see(user: User, item: Item) -> bool:
    return in_scope(user, item.projects)


def require_visible(user: User, item: Item) -> None:
    if not can_see(user, item):
        raise ServiceError(404, "NOT_FOUND", "Item not found.")
