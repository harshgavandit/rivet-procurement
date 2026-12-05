import logging
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .ai import AIError, Trace
from .db import connection, jsonb
from .evidence import QUOTE_EVIDENCE_VERSION, extract_contract, extract_quote
from .models import QuoteData, Settings, money, price
from .policy import request_policy_evidence

STAGES = ("document_extraction", "supplier_comparison", "policy_verification", "human_review")
LOG = logging.getLogger("rivet.worker")
WORKER_HEARTBEAT = Path(tempfile.gettempdir()) / "rivet-worker.heartbeat"


def score(rows, weights):
    best_cost = min((Decimal(item["pricing"]["total"]) for item in rows), default=Decimal(0))
    fastest = min((item["delivery_days"] for item in rows), default=0)
    for row in rows:
        total = Decimal(row["pricing"]["total"])
        values = {
            "cost": (best_cost + 1) / (total + 1),
            "delivery": Decimal(fastest + 1) / Decimal(row["delivery_days"] + 1),
            "availability": Decimal(str(row["availability_pct"])) / 100,
            "payment": Decimal(min(row["payment_days"], 90)) / 90,
            "performance": (Decimal("0.75") * Decimal(str(row["on_time_pct"])) / 100
                            + Decimal("0.25") * Decimal(str(row["rating"])) / 5),
        }
        row["components"] = {key: float(money(values[key] * weight)) for key, weight in weights.items()}
        row["score"] = float(money(sum(values[key] * weight for key, weight in weights.items())))


def sort_quotes(rows):
    rows.sort(key=lambda row: (row["score"] is None, -(row["score"] or 0),
                               Decimal(row["pricing"]["total"]) if row["pricing"] else Decimal("Infinity"),
                               row["supplier"].casefold(), row["quote_id"]))


def compare(request, quotes, settings):
    weights = Settings.model_validate(settings).weights.model_dump()
    required = {item["sku"]: item["quantity"] for item in request["items"]}
    rows = []
    for quote in quotes:
        row = {"quote_id": str(quote["id"]), "supplier_id": str(quote["supplier_id"]),
               "supplier": quote["supplier"], "revision": quote["revision"], "alerts": quote["alerts"],
               "score": None, "pricing": None, "components": {}, "complete": False, "active": quote["active"]}
        rows.append(row)
        if not quote["data"]:
            continue
        if quote["status"] == "validated" and quote["evidence_version"] < QUOTE_EVIDENCE_VERSION:
            row["alerts"] = [*row["alerts"], "This quotation requires a fresh analysis under the current evidence checks."]
            continue
        data = QuoteData.model_validate(quote["data"])
        offered = {item.sku: item.quantity for item in data.items}
        availability = sum(min(offered.get(sku, 0), quantity) for sku, quantity in required.items()) / sum(required.values())
        row.update(pricing=price(data), delivery_days=data.delivery_days, payment_days=data.payment_days,
                   tax_pct=str(data.tax_pct), complete=required == offered, conditions=data.conditions,
                   availability_pct=round(100 * availability, 2), on_time_pct=float(quote["on_time_pct"]),
                   rating=float(quote["rating"]))
    score([item for item in rows if item["complete"] and item["active"]], weights)
    sort_quotes(rows)
    return {"criteria": weights, "quotes": rows}


def verify(request, matrix, settings, review_date=None):
    rules = Settings.model_validate(settings)
    if review_date is None:
        reviewed = request["submitted_at"] or request["created_at"]
        review_date = reviewed.date()
    deadline = request["delivery_date"]
    if isinstance(deadline, str):
        deadline = date.fromisoformat(deadline)
    valid_count = sum(row["complete"] and row["active"] for row in matrix["quotes"])
    ranked = []
    for row in matrix["quotes"]:
        checks = []
        if valid_count < rules.minimum_quotes:
            checks.append(f"Requires at least {rules.minimum_quotes} complete quotes from active suppliers.")
        if not row["active"]:
            checks.append("Supplier is inactive.")
        if not row["complete"]:
            checks.append("Verified quote lines must match the requested SKUs and quantities exactly.")
        if row["pricing"]:
            if Decimal(row["pricing"]["total"]) > request["budget"]:
                checks.append("Landed total exceeds the approved request budget.")
            if review_date + timedelta(days=row["delivery_days"]) > deadline:
                checks.append("Quoted lead time misses the requested delivery date.")
            if row["payment_days"] < rules.minimum_payment_days:
                checks.append(f"Payment term is shorter than Net {rules.minimum_payment_days}.")
            if Decimal(row["tax_pct"]) > rules.maximum_tax_pct:
                checks.append(f"Tax exceeds the configured {rules.maximum_tax_pct}% ceiling.")
        ranked.append({**row, "eligible": not checks, "checks": checks, "score": None, "components": {}})
    score([row for row in ranked if row["eligible"]], rules.weights.model_dump())
    sort_quotes(ranked)
    winner = next((row for row in ranked if row["eligible"]), None)
    return {"quotes": ranked, "recommended_quote_id": winner["quote_id"] if winner else None,
            "verified_quote_count": valid_count, "minimum_quotes": rules.minimum_quotes,
            "estimated_savings": str(money(max(Decimal(0), request["budget"] - Decimal(winner["pricing"]["total"])))) if winner else None}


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
