"""Row-level visibility. EVERY query on meetings/actions must start from one of
these filters so a request can never reach another workspace's (or, for members,
another person's) data."""
from flask import g

_RESTRICTED = ("member", "viewer")


def meeting_scope():
    f = {"workspace_id": g.workspace_id}
    if g.role in _RESTRICTED:
        # members only see meetings they organised or were invited to
        f["$or"] = [{"attendee_ids": g.user_id}, {"organizer_id": g.user_id}]
    return f


def action_scope():
    f = {"workspace_id": g.workspace_id}
    if g.role in _RESTRICTED:
        f["assignee_id"] = g.user_id
    return f
