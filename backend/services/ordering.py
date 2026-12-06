from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException

from backend.db import jsonb
from backend.agents.extraction import QUOTE_EVIDENCE_VERSION
from backend.domain.models import Review, money
from backend.services.auth import BUYERS, REVIEWERS, get_request, lookup, require
from backend.agents.comparison import compare, verify
from backend.services.workflow_state import get_workflow, quotes_for


def add_decision(db, user, request, action, comment, work=None, quote_id=None, snapshot=None):
    return db.execute(
        """insert into decisions(org_id,request_id,workflow_id,author_id,author_name,action,comment,quote_id,snapshot)
           values(%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
        (user["org_id"], request["id"], work["id"] if work else None, user["id"], user["name"], action, comment,
         quote_id, jsonb(snapshot) if snapshot is not None else None),
    ).fetchone()


def review(db, user, request_id, body: Review):
    require(user, REVIEWERS)
    request = get_request(db, user, request_id, lock=True)
    if user["id"] == request["owner_id"] and body.action != "comment":
        raise HTTPException(403, "A different reviewer must decide this request")
    work = get_workflow(db, request_id)
    if request["status"] != "pending_approval" or not work or work["status"] != "waiting_review":
        raise HTTPException(409, "This request is not awaiting approval")
    snapshot = None
    if body.action == "approve":
        # Segregation of duties: an organization admin holds both buyer and reviewer
        # permissions, so the person who assembled this analysis cannot also award it.
        if user["id"] == work["created_by"]:
            raise HTTPException(403, "The buyer who ran this analysis cannot approve it. Ask another reviewer.")
        if not body.quote_id:
            raise HTTPException(422, "Select a quotation to approve")
        evidence = work["stages"][2]["result"]
        candidate = next((item for item in evidence["quotes"] if item["quote_id"] == str(body.quote_id)), None)
        if not candidate or not candidate["eligible"]:
            raise HTTPException(409, "The selected quote does not meet the reviewed controls")
        quotes = quotes_for(db, request_id)
        source = next(quote for quote in quotes if quote["id"] == body.quote_id)
        if source["revision"] != candidate["revision"] or not source["active"]:
            raise HTTPException(409, "The quote or supplier changed. Request a fresh comparison.")
        if any(quote["status"] == "validated" and quote["evidence_version"] < QUOTE_EVIDENCE_VERSION for quote in quotes):
            raise HTTPException(409, "Quotation evidence checks changed. Request quote changes and run a fresh analysis.")
        organization = db.execute(
            "select settings,policy_revision from organizations where id=%s for share", (user["org_id"],),
        ).fetchone()
        current_settings = organization["settings"]
        if current_settings != work["settings"]:
            raise HTTPException(409, "Organization controls changed. Request a fresh comparison.")
        if organization["policy_revision"] != evidence.get("policy_revision", 0):
            raise HTTPException(409, "Policy documents changed. Request changes and run a fresh comparison.")
        notes = [note for note in evidence.get("policy_notes", []) if note["quote_id"] in {None, str(body.quote_id)}]
        if notes and not body.policy_checked:
            raise HTTPException(422, "Confirm that the cited policy requirements are satisfied before approving.")
        current = verify(request, compare(request, quotes, current_settings), current_settings,
                         datetime.now(timezone.utc).date())
        selected = next(item for item in current["quotes"] if item["quote_id"] == str(body.quote_id))
        if not selected["eligible"]:
            raise HTTPException(409, "The quote no longer meets delivery or procurement controls")
        snapshot = {
            "quote_id": str(source["id"]), "quote_revision": source["revision"], "quote": source["data"],
            "quote_evidence_version": QUOTE_EVIDENCE_VERSION,
            "supplier_id": str(source["supplier_id"]), "supplier": source["supplier"], "document_id": str(source["document_id"]),
            "document": source["filename"], "pricing": candidate["pricing"], "request": {
                "id": str(request["id"]), "number": request["number"], "title": request["title"], "items": request["items"],
                "budget": str(request["budget"]), "department": request["department"], "delivery_date": str(request["delivery_date"]),
            },
            "policy_controls": evidence["settings"], "policy_references": evidence["policy_evidence"]["citations"],
            "policy_notes": notes, "policy_checked": bool(notes and body.policy_checked),
            "recommended_quote_id": evidence["recommended_quote_id"], "score": candidate["score"],
        }
    decision = add_decision(db, user, request, body.action, body.comment, work,
                            body.quote_id if body.action == "approve" else None, snapshot)
    if body.action == "comment":
        return {"status": request["status"], "decision_id": decision["id"]}
    request_status, workflow_status = {
        "approve": ("approved", "completed"), "reject": ("rejected", "rejected"),
        "request_changes": ("submitted", "superseded"),
        "return_to_draft": ("draft", "superseded"),
    }[body.action]
    db.execute(
        """update requests set status=%s,submitted_at=case when %s='draft' then null else submitted_at end,
           updated_at=now() where id=%s""", (request_status, request_status, request_id),
    )
    db.execute("update workflows set status=%s,finished_at=now() where id=%s", (workflow_status, work["id"]))
    db.execute(
        """update stages set status=%s,result=%s,started_at=coalesce(started_at,now()),finished_at=now()
           where workflow_id=%s and position=3""",
        ("succeeded" if body.action == "approve" else workflow_status,
         jsonb({"decision_id": str(decision["id"]), "action": body.action}), work["id"]),
    )
    return {"status": request_status, "decision_id": decision["id"]}


def approval_for(db, user, request_id, *, lock=False):
    require(user, BUYERS)
    request = get_request(db, user, request_id, lock=lock)
    if request["status"] not in {"approved", "ordered"}:
        raise HTTPException(409, "Human approval is required before preparing a purchase order")
    return request, latest_approval(db, request_id)


def latest_approval(db, request_id):
    return lookup(db, """select * from decisions where request_id=%s and action='approve'
                         order by created_at desc,id desc limit 1""", (request_id,), "Approval")


def preview_order(db, user, request_id):
    _, approval = approval_for(db, user, request_id)
    check_current_evidence(approval["snapshot"])
    return {"requires_confirmation": True, "request_id": str(request_id), "approved": approval["snapshot"]}


def check_current_evidence(snapshot):
    if snapshot.get("quote_evidence_version", 0) < QUOTE_EVIDENCE_VERSION:
        raise HTTPException(409, "Quotation evidence checks changed. Return this request for a fresh analysis and approval.")


def check_issuable(db, approval, user):
    if approval["author_id"] == user["id"]:
        raise HTTPException(403, "The reviewer who approved this quote cannot also issue its purchase order.")
    snapshot = approval["snapshot"]
    check_current_evidence(snapshot)
    supplier = db.execute("select active from suppliers where id=%s for share", (snapshot["supplier_id"],)).fetchone()
    if not supplier or not supplier["active"]:
        raise HTTPException(409, "The approved supplier is inactive. Return the request to its author for a new review.")
    delivery = date.fromisoformat(snapshot["request"]["delivery_date"])
    earliest = datetime.now(timezone.utc).date() + timedelta(days=snapshot["quote"]["delivery_days"])
    if earliest > delivery:
        raise HTTPException(409, "The quote can no longer meet the approved delivery date. Return the request to its author.")


def reopen_approved(db, user, request_id, comment):
    request, approval = approval_for(db, user, request_id, lock=True)
    if request["status"] != "approved":
        raise HTTPException(409, "Only an approved request without an issued order can be returned")
    decision = add_decision(db, user, request, "approval_returned", comment,
                            snapshot={"previous_approval_id": str(approval["id"])})
    db.execute(
        "update requests set status='draft',submitted_at=null,updated_at=now() where id=%s", (request_id,),
    )
    return {"status": "draft", "decision_id": decision["id"]}


def propose(db, user, request_id):
    request, approval = approval_for(db, user, request_id, lock=True)
    if request["status"] != "approved":
        raise HTTPException(409, "This request already has a purchase order")
    check_issuable(db, approval, user)
    proposal = db.execute(
        """insert into tool_proposals(org_id,request_id,approval_id,actor_id)
           values(%s,%s,%s,%s) on conflict(org_id,approval_id) do update
           set actor_id=excluded.actor_id,expires_at=now()+interval '30 minutes' returning id,expires_at""",
        (user["org_id"], request_id, approval["id"], user["id"]),
    ).fetchone()
    return {**proposal, "requires_confirmation": True, "approved": approval["snapshot"]}


def issue(db, user, proposal_id):
    require(user, BUYERS)
    proposal = lookup(db, "select * from tool_proposals where id=%s", (proposal_id,), "Order proposal")
    request = get_request(db, user, proposal["request_id"], lock=True)
    proposal = lookup(db, "select * from tool_proposals where id=%s for update", (proposal_id,), "Order proposal")
    if proposal["actor_id"] != user["id"]:
        raise HTTPException(403, "The buyer who prepared the proposal must confirm it")
    if proposal["order_id"]:
        return lookup(db, "select * from orders where id=%s", (proposal["order_id"],), "Order")
    if request["status"] != "approved":
        raise HTTPException(409, "Current human approval is required before issuing a purchase order")
    approval = latest_approval(db, request["id"])
    if proposal["expires_at"] <= datetime.now(timezone.utc) or approval["id"] != proposal["approval_id"]:
        raise HTTPException(409, "Prepare a fresh order proposal before confirming")
    check_issuable(db, approval, user)
    snapshot = approval["snapshot"]
    history = db.execute(
        "select author_name,action,comment,created_at from decisions where request_id=%s order by created_at",
        (request["id"],),
    ).fetchall()
    snapshot["approval_history"] = [{**row, "created_at": row["created_at"].isoformat()} for row in history]
    snapshot["issued_by"] = user["name"]
    total = money(snapshot["pricing"]["total"])
    row = db.execute(
        """insert into orders(org_id,request_id,quote_id,status,total,savings,snapshot)
           values(%s,%s,%s,'issued',%s,%s,%s) returning *""",
        (user["org_id"], request["id"], approval["quote_id"], total, max(0, request["budget"] - total), jsonb(snapshot)),
    ).fetchone()
    db.execute("update tool_proposals set order_id=%s where id=%s", (row["id"], proposal_id))
    db.execute("update requests set status='ordered',updated_at=now() where id=%s", (request["id"],))
    return row
