from backend.db import connection
from backend.services.auth import admit, require


def ai_admit(user):
    require(user)
    with connection() as db:
        admit(db, f"ai:{user['org_id']}", 40)
        admit(db, f"ai:user:{user['id']}", 15)


def save_trace(user, trace):
    if trace.events:
        with connection(user["org_id"]) as db:
            trace.flush(db, user["org_id"])
