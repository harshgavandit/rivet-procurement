import logging
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from backend.agents.comparison import compare, verify
from backend.agents.extraction import QUOTE_EVIDENCE_VERSION, extract_contract, extract_quote
from backend.agents.policy import request_policy_evidence
from backend.ai.client import AIError, Trace
from backend.db import connection, jsonb
from backend.services.workflow_state import STAGES, quotes_for


LOG = logging.getLogger("rivet.worker")
WORKER_HEARTBEAT = Path(tempfile.gettempdir()) / "rivet-worker.heartbeat"


def run_extraction(db, request, trace):
    attachments = db.execute(
        """select id,pages from documents where request_id=%s and kind in ('contract','supporting')
           and extraction_status='pending'""", (request["id"],),
    ).fetchall()
    for doc in attachments:
        result = extract_contract(doc["pages"], trace)
        db.execute("update documents set extracted=%s,extraction_status='extracted' where id=%s",
                   (jsonb(result), doc["id"]))
    pending = db.execute(
        """select q.id,d.pages,d.id as document_id from quotes q join documents d
           on (q.org_id,q.document_id)=(d.org_id,d.id) where q.request_id=%s
           and (q.status='pending' or (q.status='validated' and q.evidence_version<%s))""",
        (request["id"], QUOTE_EVIDENCE_VERSION),
    ).fetchall()
    for quote in pending:
        try:
            data, alerts = extract_quote(quote["pages"], trace)
        except AIError as error:
            if error.code != "invalid_model_output":
                raise
            data, alerts = None, ["The provider returned no valid quote data. Review the source."]
        status = "validated" if data else "needs_correction"
        db.execute("update quotes set data=%s,status=%s,alerts=%s,evidence_version=%s where id=%s",
                   (jsonb(data.model_dump(mode="json")) if data else None, status, jsonb(alerts),
                    QUOTE_EVIDENCE_VERSION, quote["id"]))
        db.execute("update documents set extraction_status=%s where id=%s", (status, quote["document_id"]))
    quotes = quotes_for(db, request["id"])
    return {"documents_processed": len(pending) + len(attachments),
            "validated": sum(quote["data"] is not None for quote in quotes),
            "needs_correction": sum(quote["data"] is None for quote in quotes)}


def run_stage(db, work, request, trace):
    if work["stage"] == 0:
        return run_extraction(db, request, trace)
    if work["stage"] == 1:
        return compare(request, quotes_for(db, request["id"]), work["settings"])
    matrix = db.execute("select result from stages where workflow_id=%s and position=1 and status='succeeded'",
                        (work["id"],)).fetchone()["result"]
    checked_on = datetime.now(timezone.utc).date()
    result = verify(request, matrix, work["settings"], checked_on)
    result["checked_on"] = checked_on.isoformat()
    result["policy_revision"] = db.execute(
        "select policy_revision from organizations where id=%s", (work["org_id"],),
    ).fetchone()["policy_revision"]
    result["policy_evidence"], result["policy_notes"] = request_policy_evidence(db, work["org_id"], request, result, trace)
    result["settings"] = work["settings"]
    return result


def claim(org_id):
    with connection(org_id) as db:
        work = db.execute(
            """select w.* from workflows w join requests r on (r.org_id,r.id)=(w.org_id,w.request_id)
               where w.status='queued' and w.available_at<=now() order by w.available_at,w.created_at
               limit 1 for update of r skip locked""",
        ).fetchone()
        if not work:
            return None
        db.execute("update workflows set available_at=now()+interval '180 seconds' where id=%s", (work["id"],))
        db.execute(
            """update stage_attempts set status='abandoned',error='lease_expired',finished_at=now()
               where workflow_id=%s and position=%s and status='running'""", (work["id"], work["stage"]),
        )
        stage = db.execute(
            """update stages set status='running',attempts=attempts+1, started_at=now(),finished_at=null,error=null
               where workflow_id=%s and position=%s returning attempts""", (work["id"], work["stage"]),
        ).fetchone()
        db.execute(
            """insert into stage_attempts(org_id,workflow_id,position,attempt,status)
               values(%s,%s,%s,%s,'running')""", (org_id, work["id"], work["stage"], stage["attempts"]),
        )
        return work["id"], work["request_id"], work["stage"], stage["attempts"]


def tick(org_id, executor=run_stage):
    lease = claim(org_id)
    if not lease:
        return False
    workflow_id, request_id, stage, attempt = lease
    trace = Trace()
    with connection(org_id) as db:
        request = db.execute("select * from requests where id=%s for update", (request_id,)).fetchone()
        work = db.execute("select * from workflows where id=%s", (workflow_id,)).fetchone()
        checkpoint = db.execute("select attempts,retry_count from stages where workflow_id=%s and position=%s",
                                (workflow_id, stage)).fetchone()
        if work["status"] != "queued" or work["stage"] != stage or checkpoint["attempts"] != attempt:
            return True
        try:
            with db.transaction():
                result = executor(db, work, request, trace)
        except Exception as error:
            code = error.code if isinstance(error, AIError) else "stage_failed"
            retry = isinstance(error, AIError) and error.retry and checkpoint["retry_count"] < 2
            db.execute(
                """update stages set status=%s,error=%s,finished_at=now(),retry_count=retry_count+%s
                   where workflow_id=%s and position=%s""",
                ("retrying" if retry else "failed", code, int(retry), workflow_id, stage),
            )
            db.execute(
                """update stage_attempts set status=%s,error=%s,finished_at=now()
                   where workflow_id=%s and position=%s and attempt=%s""",
                ("retrying" if retry else "failed", code, workflow_id, stage, attempt),
            )
            if retry:
                delay = 5 * 2 ** checkpoint["retry_count"]
                db.execute("update workflows set available_at=now()+%s * interval '1 second' where id=%s",
                           (delay, workflow_id))
            else:
                db.execute("update workflows set status='failed',finished_at=now() where id=%s", (workflow_id,))
            LOG.warning("workflow stage failed stage=%s code=%s", STAGES[stage], code)
        else:
            db.execute(
                """update stages set status='succeeded',result=%s,finished_at=now() where workflow_id=%s and position=%s""",
                (jsonb(result), workflow_id, stage),
            )
            db.execute(
                """update stage_attempts set status='succeeded',finished_at=now()
                   where workflow_id=%s and position=%s and attempt=%s""", (workflow_id, stage, attempt),
            )
            if stage == 2:
                db.execute("update workflows set stage=3,status='waiting_review' where id=%s", (workflow_id,))
                db.execute("update stages set status='waiting_review' where workflow_id=%s and position=3", (workflow_id,))
                db.execute("update requests set status='pending_approval',updated_at=now() where id=%s", (request_id,))
            else:
                db.execute("update workflows set stage=stage+1,available_at=now() where id=%s", (workflow_id,))
        trace.flush(db, org_id, workflow_id)
    return True


def purge_expired(db):
    """Drop expired sessions and rate-limit windows older than one hour."""
    db.execute("delete from sessions where expires_at<now()")
    db.execute("delete from rate_windows where bucket<floor(extract(epoch from now())/60)-60")


def worker_healthy():
    try:
        # A single extraction stage can process several uploads with bounded provider timeouts.
        return time.time() - WORKER_HEARTBEAT.stat().st_mtime < 240
    except FileNotFoundError:
        return False


def run_forever():
    WORKER_HEARTBEAT.unlink(missing_ok=True)
    housekeeping = 0.0
    while True:
        try:
            if time.monotonic() - housekeeping > 600:
                with connection() as db:
                    purge_expired(db)
                housekeeping = time.monotonic()
            with connection() as db:
                organizations = db.execute("select id from organizations order by id").fetchall()
            WORKER_HEARTBEAT.touch()
            worked = False
            for organization in organizations:
                worked = tick(organization["id"]) or worked
                WORKER_HEARTBEAT.touch()
        except Exception:
            LOG.warning("worker database unavailable; retrying")
            worked = False
        time.sleep(0.06 if worked else 0.8)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_forever()
