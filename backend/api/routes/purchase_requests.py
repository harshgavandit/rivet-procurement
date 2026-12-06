from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from backend.agents.extraction import QUOTE_EVIDENCE_VERSION
from backend.db import connection, jsonb
from backend.db.search import like
from backend.domain.models import Correction, RequestInput, Review
from backend.services.auth import BUYERS, User, get_request, lookup, require
from backend.services.documents import read_upload, store_document
from backend.services.ordering import add_decision, review
from backend.services.workflow_state import get_workflow, quotes_for


router = APIRouter()


@router.get("/api/requests")
def list_requests(user: User, status: str = "", q: str = Query("", max_length=160), limit: int = Query(100, ge=1, le=200),
                  offset: int = Query(0, ge=0)):
    require(user)
    owner = user["id"] if user["role"] == "employee" else None
    with connection(user["org_id"]) as db:
        return db.execute(
            """select r.*,u.name as owner from requests r join users u on u.id=r.owner_id
               where (%s::uuid is null or r.owner_id=%s) and (%s='' or r.status=%s)
                 and (%s='' or concat(r.title,' ',r.department,' PR-',r.number) ilike %s)
               order by r.updated_at desc,r.number desc limit %s offset %s""",
            (owner, owner, status, status, q, like(q), limit, offset),
        ).fetchall()


@router.post("/api/requests", status_code=201)
def create_request(body: RequestInput, user: User):
    require(user, BUYERS | {"employee"})
    if body.delivery_date < datetime.now(timezone.utc).date():
        raise HTTPException(422, "Delivery date cannot be in the past")
    with connection(user["org_id"]) as db:
        return db.execute(
            """insert into requests(org_id,owner_id,title,department,priority,budget,delivery_date,items)
               values(%s,%s,%s,%s,%s,%s,%s,%s) returning *""",
            (user["org_id"], user["id"], body.title, body.department, body.priority, body.budget, body.delivery_date,
             jsonb([item.model_dump() for item in body.items])),
        ).fetchone()


@router.patch("/api/requests/{request_id}")
def edit_request(request_id: UUID, body: RequestInput, user: User):
    require(user, BUYERS | {"employee"})
    if body.delivery_date < datetime.now(timezone.utc).date():
        raise HTTPException(422, "Delivery date cannot be in the past")
    with connection(user["org_id"]) as db:
        doc = get_request(db, user, request_id, lock=True)
        if doc["owner_id"] != user["id"] or doc["status"] != "draft":
            raise HTTPException(409, "Only the author can edit a draft")
        return db.execute(
            """update requests set title=%s,department=%s,priority=%s,budget=%s,delivery_date=%s,items=%s,updated_at=now()
               where id=%s returning *""",
            (body.title, body.department, body.priority, body.budget, body.delivery_date,
             jsonb([item.model_dump() for item in body.items]), request_id),
        ).fetchone()


@router.get("/api/requests/{request_id}")
def request_detail(request_id: UUID, user: User):
    require(user)
    with connection(user["org_id"]) as db:
        row = get_request(db, user, request_id)
        row["documents"] = db.execute(
            "select id,title,filename,kind,extracted,extraction_status from documents where request_id=%s order by created_at",
            (request_id,),
        ).fetchall()
        row["quotes"] = quotes_for(db, request_id)
        row["workflow"] = get_workflow(db, request_id)
        row["orders"] = db.execute(
            "select id,number,status from orders where request_id=%s order by number desc", (request_id,),
        ).fetchall()
        row["history"] = db.execute(
            """select id,author_name,action,comment,created_at,quote_id from decisions
               where request_id=%s order by created_at,id""", (request_id,),
        ).fetchall()
        return row


@router.post("/api/requests/{request_id}/submit")
def submit_request(request_id: UUID, user: User):
    require(user, BUYERS | {"employee"})
    with connection(user["org_id"]) as db:
        row = get_request(db, user, request_id, lock=True)
        if row["owner_id"] != user["id"] or row["status"] != "draft":
            raise HTTPException(409, "Only the author can submit a draft")
        if row["delivery_date"] < datetime.now(timezone.utc).date():
            raise HTTPException(422, "Update the requested delivery date before submitting")
        db.execute("update requests set status='submitted',submitted_at=now(),updated_at=now() where id=%s", (request_id,))
        add_decision(db, user, row, "submitted", "Submitted for procurement review.")
        return {"status": "submitted"}


@router.post("/api/requests/{request_id}/documents", status_code=201)
def attach_document(request_id: UUID, user: User, file: UploadFile = File(...),
                    kind: Literal["supporting", "contract"] = Form("supporting")):
    require(user, BUYERS | {"employee"})
    with connection(user["org_id"]) as db:
        request = get_request(db, user, request_id, lock=True)
        if (request["status"] not in {"draft", "submitted"}
                or (user["role"] == "employee" and request["status"] != "draft")):
            raise HTTPException(409, "Documents can be attached before processing begins")
        count = db.execute("select count(*) as n from documents where request_id=%s and kind<>'quotation'",
                           (request_id,)).fetchone()["n"]
        if count >= 5:
            raise HTTPException(409, "A request can have up to five supporting documents")
        return store_document(db, user, *read_upload(file), kind, request_id)


@router.get("/api/documents/{document_id}")
def document(document_id: UUID, user: User):
    require(user)
    with connection(user["org_id"]) as db:
        doc = lookup(db, """select id,request_id,kind,title,filename,pages,extracted,extraction_status
                           from documents where id=%s""", (document_id,), "Document")
        if doc["request_id"]:
            get_request(db, user, doc["request_id"])
        return doc


def prepare_changes(db, request):
    if request["status"] == "submitted":
        return
    work = get_workflow(db, request["id"])
    if request["status"] != "in_review" or not work or work["status"] != "failed":
        raise HTTPException(409, "Request changes before updating quotations under review")
    db.execute("update workflows set status='superseded',finished_at=now() where id=%s", (work["id"],))
    db.execute("update requests set status='submitted',updated_at=now() where id=%s", (request["id"],))


@router.post("/api/requests/{request_id}/quotes", status_code=201)
def upload_quote(request_id: UUID, user: User, supplier_id: UUID = Form(...), file: UploadFile = File(...)):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        request = get_request(db, user, request_id, lock=True)
        prepare_changes(db, request)
        lookup(db, "select id from suppliers where id=%s and active", (supplier_id,), "Active supplier")
        quote = db.execute("select id from quotes where request_id=%s and supplier_id=%s",
                           (request_id, supplier_id)).fetchone()
        count = db.execute("select count(*) as n from quotes where request_id=%s", (request_id,)).fetchone()["n"]
        if not quote and count >= 8:
            raise HTTPException(409, "A request can have up to eight distinct supplier quotations")
        doc = store_document(db, user, *read_upload(file), "quotation", request_id)
        return db.execute(
            """insert into quotes(org_id,request_id,supplier_id,document_id) values(%s,%s,%s,%s)
               on conflict(org_id,request_id,supplier_id) do update set document_id=excluded.document_id,
               revision=quotes.revision+1,status='pending',data=null,alerts='[]',evidence_version=0 returning *""",
            (user["org_id"], request_id, supplier_id, doc["id"]),
        ).fetchone()


@router.patch("/api/requests/{request_id}/quotes/{quote_id}")
def correct_quote(request_id: UUID, quote_id: UUID, body: Correction, user: User):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        request = get_request(db, user, request_id, lock=True)
        prepare_changes(db, request)
        old = lookup(db, "select id,data,alerts,revision,document_id from quotes where id=%s and request_id=%s",
                     (quote_id, request_id), "Quotation")
        row = db.execute(
            """update quotes set data=%s,status='corrected',revision=revision+1,evidence_version=%s where id=%s returning *""",
            (jsonb(body.data.model_dump(mode="json")), QUOTE_EVIDENCE_VERSION, quote_id),
        ).fetchone()
        db.execute("update documents set extraction_status='corrected' where id=%s", (old["document_id"],))
        add_decision(db, user, request, "quote_corrected", body.comment, quote_id=quote_id, snapshot={
            "previous": old["data"], "previous_revision": old["revision"], "corrected": row["data"],
        })
        return row


@router.post("/api/requests/{request_id}/review")
def review_request(request_id: UUID, body: Review, user: User):
    with connection(user["org_id"]) as db:
        return review(db, user, request_id, body)
