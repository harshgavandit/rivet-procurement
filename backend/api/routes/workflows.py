from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from backend.db import connection
from backend.services.auth import BUYERS, User, admit, get_request, lookup, require
from backend.services.workflow_state import load_stages, queue


router = APIRouter()


@router.post("/api/requests/{request_id}/run", status_code=202)
def start_workflow(request_id: UUID, user: User):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        request = get_request(db, user, request_id, lock=True)
        if request["status"] != "submitted":
            raise HTTPException(409, "Only a submitted request can start a new workflow")
        if not db.execute("select 1 from quotes where request_id=%s", (request_id,)).fetchone():
            raise HTTPException(409, "Upload at least one supplier quotation")
        admit(db, f"run:{user['org_id']}", 30)
        return queue(db, request, user)


@router.post("/api/workflows/{workflow_id}/retry", status_code=202)
def retry_workflow(workflow_id: UUID, user: User):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        work = lookup(db, "select * from workflows where id=%s", (workflow_id,), "Workflow")
        get_request(db, user, work["request_id"], lock=True)
        work = lookup(db, "select * from workflows where id=%s", (workflow_id,), "Workflow")
        if work["status"] != "failed":
            raise HTTPException(409, "Only failed workflows can be resumed")
        admit(db, f"run:{user['org_id']}", 30)
        db.execute("""update stages set status='pending',error=null,retry_count=0
                      where workflow_id=%s and position=%s""", (workflow_id, work["stage"]))
        db.execute("update workflows set status='queued',available_at=now(),finished_at=null where id=%s", (workflow_id,))
        return {"status": "queued", "stage": work["stage"]}


@router.get("/api/workflows")
def workflows(user: User, limit: int = Query(75, ge=1, le=150)):
    require(user)
    owner = user["id"] if user["role"] == "employee" else None
    with connection(user["org_id"]) as db:
        return db.execute(
            """select w.*,r.title,r.number,s.name as stage_name,s.status as stage_status,s.attempts,s.error
               from workflows w join requests r on (r.org_id,r.id)=(w.org_id,w.request_id)
               join stages s on (w.org_id,w.id,w.stage)=(s.org_id,s.workflow_id,s.position)
               where (%s::uuid is null or r.owner_id=%s) order by w.created_at desc limit %s""",
            (owner, owner, limit),
        ).fetchall()


@router.get("/api/workflows/{workflow_id}")
def workflow_detail(workflow_id: UUID, user: User):
    require(user)
    with connection(user["org_id"]) as db:
        work = lookup(db, "select * from workflows where id=%s", (workflow_id,), "Workflow")
        get_request(db, user, work["request_id"])
        work["stages"] = load_stages(db, workflow_id)
        return work
