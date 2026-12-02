"""Role-based access control: the single source of truth for who may do what.

Roles are stored per membership (workspace), never in the JWT, so changing a
role or removing someone takes effect on their very next request.
"""

ROLES = ("owner", "admin", "manager", "member", "viewer")

_ALL = set(ROLES)
_MANAGER_UP = {"owner", "admin", "manager"}
_ADMIN_UP = {"owner", "admin"}
_WORKING = {"owner", "admin", "manager", "member"}  # viewer reserved: no data access yet

PERMISSIONS = {
    # team
    "team.view": _ALL,
    "team.invite": _ADMIN_UP,
    "team.manage": _ADMIN_UP,
    "workspace.rename": {"owner"},
    "workspace.transfer": {"owner"},
    # meetings (members only see meetings they attend: see utils/access.py)
    "meeting.create": _MANAGER_UP,
    "meeting.edit": _MANAGER_UP,
    "meeting.delete": _MANAGER_UP,
    "meeting.read": _WORKING,
    "meeting.ask": _WORKING,
    # action items / tasks
    "action.read": _WORKING,
    "action.create": _MANAGER_UP,
    "action.edit": _MANAGER_UP,      # text, priority, deadline, assignee, reopen
    "action.status": _WORKING,       # members: own assigned tasks only (enforced in route)
    "action.delete": _MANAGER_UP,
    "activity.view": _MANAGER_UP,
    "comment.read": _WORKING,
    "comment.write": _WORKING,
    "stats.team": _MANAGER_UP,
    "ai.ask": _WORKING,
    # analytics
    "stats.view": _WORKING,
}


def can(role, permission):
    return role in PERMISSIONS.get(permission, ())


def is_manager_up(role):
    return role in _MANAGER_UP


def assignable_roles(actor_role):
    """Roles the actor may hand out when inviting or changing a role.
    Nobody can grant 'owner' (use ownership transfer). 'viewer' is reserved
    for later (decision 7) so it cannot be handed out yet."""
    if actor_role == "owner":
        return {"admin", "manager", "member"}
    if actor_role == "admin":
        return {"manager", "member"}
    return set()


def can_manage_target(actor_role, target_role):
    """May the actor change/remove someone currently holding target_role?"""
    if actor_role == "owner":
        return target_role != "owner"
    if actor_role == "admin":
        return target_role in {"manager", "member", "viewer"}
    return False
