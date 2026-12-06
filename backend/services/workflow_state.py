from backend.db import jsonb
from backend.domain.models import Settings


STAGES = ("document_extraction", "supplier_comparison", "policy_verification", "human_review")


def queue(db, request, user):
    settings = db.execute("select settings from organizations where id=%s", (user["org_id"],)).fetchone()["settings"]
    Settings.model_validate(settings)
    work = db.execute(
        """insert into workflows(org_id,request_id,created_by,status,settings)
           values(%s,%s,%s,'queued',%s) returning *""",
        (user["org_id"], request["id"], user["id"], jsonb(settings)),
    ).fetchone()
    with db.cursor() as cursor:
        cursor.executemany("insert into stages(org_id,workflow_id,position,name) values(%s,%s,%s,%s)",
                           [(user["org_id"], work["id"], index, name) for index, name in enumerate(STAGES)])
    db.execute("update requests set status='in_review',updated_at=now() where id=%s", (request["id"],))
    return work


def load_stages(db, workflow_id):
    stages = db.execute("select * from stages where workflow_id=%s order by position", (workflow_id,)).fetchall()
    attempts = db.execute(
        "select * from stage_attempts where workflow_id=%s order by position,attempt", (workflow_id,),
    ).fetchall()
    for stage in stages:
        stage["attempt_history"] = [attempt for attempt in attempts if attempt["position"] == stage["position"]]
    return stages


def get_workflow(db, request_id):
    work = db.execute("select * from workflows where request_id=%s order by created_at desc limit 1", (request_id,)).fetchone()
    if work:
        work["stages"] = load_stages(db, work["id"])
    return work


def quotes_for(db, request_id):
    return db.execute(
        """select q.*,s.name as supplier,s.active,s.on_time_pct,s.rating,d.filename
           from quotes q join suppliers s on (s.org_id,s.id)=(q.org_id,q.supplier_id)
           join documents d on (d.org_id,d.id)=(q.org_id,q.document_id)
           where q.request_id=%s order by q.created_at""", (request_id,),
    ).fetchall()
