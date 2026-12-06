from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from backend.db import connection
from backend.domain.models import Comment, Payload
from backend.services.auth import BUYERS, User, get_request, lookup, require
from backend.services.ordering import add_decision, issue, preview_order, propose, reopen_approved


router = APIRouter()


@router.get("/api/requests/{request_id}/order-preview")
def order_preview(request_id: UUID, user: User):
    with connection(user["org_id"]) as db:
        return preview_order(db, user, request_id)


@router.post("/api/requests/{request_id}/order-proposal", status_code=201)
def draft_order(request_id: UUID, user: User):
    with connection(user["org_id"]) as db:
        return propose(db, user, request_id)


class ReopenApproval(Payload):
    comment: Comment


@router.post("/api/requests/{request_id}/return-approved")
def return_approved(request_id: UUID, body: ReopenApproval, user: User):
    with connection(user["org_id"]) as db:
        return reopen_approved(db, user, request_id, body.comment)


@router.post("/api/order-proposals/{proposal_id}/confirm", status_code=201)
def confirm_order(proposal_id: UUID, user: User):
    with connection(user["org_id"]) as db:
        return issue(db, user, proposal_id)


@router.get("/api/orders")
def orders(user: User, status: str = "", limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
    require(user)
    owner = user["id"] if user["role"] == "employee" else None
    with connection(user["org_id"]) as db:
        return db.execute(
            """select o.id,o.request_id,o.number,o.status,o.total,o.savings,o.created_at,
               o.snapshot->>'supplier' as supplier,r.title from orders o
               join requests r on (r.org_id,r.id)=(o.org_id,o.request_id)
               where (%s::uuid is null or r.owner_id=%s) and (%s='' or o.status=%s)
               order by o.created_at desc limit %s offset %s""", (owner, owner, status, status, limit, offset),
        ).fetchall()


class OrderStatus(Payload):
    status: Literal["acknowledged", "received", "cancelled"]


@router.get("/api/orders/{order_id}")
def order_detail(order_id: UUID, user: User):
    require(user)
    with connection(user["org_id"]) as db:
        row = lookup(db, "select * from orders where id=%s", (order_id,), "Order")
        get_request(db, user, row["request_id"])
        return row


@router.patch("/api/orders/{order_id}")
def update_order(order_id: UUID, body: OrderStatus, user: User):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        link = lookup(db, "select request_id from orders where id=%s", (order_id,), "Order")
        request = get_request(db, user, link["request_id"], lock=True)
        row = lookup(db, "select * from orders where id=%s for update", (order_id,), "Order")
        if body.status == "cancelled" and row["status"] == "cancelled":
            return row
        transitions = {"issued": {"acknowledged", "cancelled"}, "acknowledged": {"received", "cancelled"}}
        if body.status not in transitions.get(row["status"], set()):
            raise HTTPException(409, "This order status transition is not allowed")
        add_decision(db, user, request, f"order_{body.status}",
                     f"Purchase order PO-{row['number']:04d} marked {body.status}.",
                     snapshot={"order_id": str(order_id)})
        updated = db.execute("update orders set status=%s where id=%s returning *", (body.status, order_id)).fetchone()
        if body.status == "cancelled":
            db.execute(
                "update requests set status='draft',submitted_at=null,updated_at=now() where id=%s", (request["id"],),
            )
        return updated
