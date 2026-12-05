import logging
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field

from . import config
from .ai import AIError, Trace
from .db import connection, jsonb
from .evidence import QUOTE_EVIDENCE_VERSION, cited_answer, index_document, read_upload, search_policies, store_document
from .models import (
    Comment, Correction, Login, MemberInput, OrganizationInput, Payload, Question, RequestInput,
    Review, Settings, SupplierInput, TenantRole,
)
from .ordering import add_decision, issue, preview_order, propose, reopen_approved, review
from .security import BUYERS, User, admit, get_request, login, lookup, password_hash, require
from .tools import dispatch, select_tool
from .workflow import get_workflow, load_stages, queue, quotes_for

app = FastAPI(title="Rivet Procurement", version="1.0.0")


def like(text):
    """Match user search text literally inside an ILIKE pattern."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


LOG = logging.getLogger("rivet.api")
MAX_BODY = 3 * 1024 * 1024


class UploadLimit:
    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.application(scope, receive, send)
        size = 0
        headers = dict(scope["headers"])
        content_length = headers.get(b"content-length", b"0")
        if content_length.isdigit() and int(content_length) > MAX_BODY:
            response = JSONResponse({"detail": "Request body is too large"}, status_code=413)
            return await response(scope, receive, send)

        async def limited_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:
                raise HTTPException(413, "Request body is too large")
            return message

        await self.application(scope, limited_receive, send)


app.add_middleware(UploadLimit)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    del request
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()
    ]})


@app.exception_handler(psycopg.IntegrityError)
async def conflict(request, exc):
    del request, exc
    return JSONResponse(status_code=409, content={"detail": "This record already exists or conflicts with current data"})


@app.exception_handler(psycopg.Error)
async def database_error(request, exc):
    del request, exc
    LOG.warning("database operation failed")
    return JSONResponse(status_code=503, content={"detail": "The database is temporarily unavailable"})


@app.exception_handler(AIError)
async def ai_error(request, exc):
    del request
    status = 503 if exc.retry else 502
    return JSONResponse(status_code=status, content={
        "detail": "The AI provider could not complete this operation. Please retry or check the workflow.",
        "code": exc.code,
    }, headers={"Retry-After": "10"} if exc.retry else None)


@app.get("/api/health")
def health():
    with connection() as db:
        actual = db.execute("select extversion from pg_extension where extname='vector'").fetchone()
    if not actual:
        raise HTTPException(503, "The vector extension is not ready")
    return {"status": "ready", "vector": actual["extversion"]}


@app.post("/api/auth/login")
def sign_in(body: Login, request: Request):
    return login(body, request)


@app.post("/api/auth/logout")
def sign_out(user: User):
    with connection() as db:
        db.execute("delete from sessions where token_hash=%s", (user["token_hash"],))
    return {"ok": True}


@app.get("/api/me")
def me(user: User):
    return {key: value for key, value in user.items() if key != "token_hash"}


@app.get("/api/dashboard")
def dashboard(user: User):
    require(user)
    employee = user["id"] if user["role"] == "employee" else None
    with connection(user["org_id"]) as db:
        request_metrics = db.execute(
            """select count(*) as total_requests, count(*) filter(where status='pending_approval') as pending_approvals,
                      count(*) filter(where status='in_review') as in_review
               from requests where (%s::uuid is null or owner_id=%s)""", (employee, employee),
        ).fetchone()
        order_metrics = db.execute(
            """select count(*) filter(where o.status<>'cancelled') as approved_orders,
                      coalesce(sum(o.total) filter(where o.status<>'cancelled'),0) as expenses,
                      coalesce(sum(o.savings) filter(where o.status<>'cancelled'),0) as savings
               from orders o join requests r on (r.org_id,r.id)=(o.org_id,o.request_id)
               where (%s::uuid is null or r.owner_id=%s)""", (employee, employee),
        ).fetchone()
        live_metrics = db.execute(
            """select count(*) as ai_requests, coalesce(sum(input_tokens+output_tokens),0) as tokens,
                      coalesce(sum(estimated_usd),0) as ai_cost, coalesce(round(avg(latency_ms)),0) as processing_ms,
                      count(*) filter(where error_code is not null) as failed_ai,
                      count(*) filter(where estimated_usd is null and error_code is null) as unpriced
               from ai_traces where (%s::uuid is null or workflow_id in
                   (select w.id from workflows w join requests r on (r.org_id,r.id)=(w.org_id,w.request_id)
                    where r.owner_id=%s))""", (employee, employee),
        ).fetchone()
        active = db.execute("select count(*) as value from suppliers where active").fetchone()["value"]
        spend = db.execute(
            """with periods as (
                 select generate_series(date_trunc('month',now())-interval '6 months',date_trunc('month',now()),
                         interval '1 month') as month
               ), paid as (
                 select date_trunc('month',o.created_at) as month,sum(o.total) as total
                 from orders o join requests r on (o.org_id,o.request_id)=(r.org_id,r.id)
                 where o.status<>'cancelled' and (%s::uuid is null or r.owner_id=%s) group by 1
               )
               select to_char(periods.month,'Mon') as month,coalesce(paid.total,0) as total
               from periods left join paid using(month) order by periods.month""", (employee, employee),
        ).fetchall()
        breakdown = db.execute(
            """select status,count(*) as count from requests where (%s::uuid is null or owner_id=%s)
               group by status order by status""", (employee, employee),
        ).fetchall()
        return {**request_metrics, **order_metrics, **live_metrics, "active_suppliers": active,
                "spend": spend, "breakdown": breakdown, "ai_mode": "openai" if config.LIVE else "demo"}


@app.get("/api/requests")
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


@app.post("/api/requests", status_code=201)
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


@app.patch("/api/requests/{request_id}")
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


@app.get("/api/requests/{request_id}")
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


@app.post("/api/requests/{request_id}/submit")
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


@app.post("/api/requests/{request_id}/documents", status_code=201)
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


@app.get("/api/documents/{document_id}")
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


@app.post("/api/requests/{request_id}/quotes", status_code=201)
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


@app.patch("/api/requests/{request_id}/quotes/{quote_id}")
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


@app.post("/api/requests/{request_id}/run", status_code=202)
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


@app.post("/api/workflows/{workflow_id}/retry", status_code=202)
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


@app.get("/api/workflows")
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


@app.get("/api/workflows/{workflow_id}")
def workflow_detail(workflow_id: UUID, user: User):
    require(user)
    with connection(user["org_id"]) as db:
        work = lookup(db, "select * from workflows where id=%s", (workflow_id,), "Workflow")
        get_request(db, user, work["request_id"])
        work["stages"] = load_stages(db, workflow_id)
        return work


@app.post("/api/requests/{request_id}/review")
def review_request(request_id: UUID, body: Review, user: User):
    with connection(user["org_id"]) as db:
        return review(db, user, request_id, body)


@app.get("/api/suppliers")
def suppliers(user: User, q: str = Query("", max_length=160), category: str = Query("", max_length=160),
              active: bool | None = None, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
    require(user, BUYERS | {"approver"})
    with connection(user["org_id"]) as db:
        return db.execute(
            """select * from suppliers where (%s='' or concat(name,' ',category,' ',products::text) ilike %s)
               and (%s='' or category=%s) and (%s::boolean is null or active=%s)
               order by name limit %s offset %s""", (q, like(q), category, category, active, active, limit, offset),
        ).fetchall()


class SupplierComparison(Payload):
    ids: Annotated[list[UUID], Field(min_length=2, max_length=8)]


@app.get("/api/suppliers/categories")
def supplier_categories(user: User):
    require(user, BUYERS | {"approver"})
    with connection(user["org_id"]) as db:
        return [row["category"] for row in db.execute("select distinct category from suppliers order by category")]


@app.post("/api/suppliers/compare")
def compare_suppliers(body: SupplierComparison, user: User):
    require(user, BUYERS | {"approver"})
    if len(set(body.ids)) != len(body.ids):
        raise HTTPException(422, "Select different suppliers")
    with connection(user["org_id"]) as db:
        rows = db.execute(
            """select s.*,(select count(*) from quotes q where (q.org_id,q.supplier_id)=(s.org_id,s.id)) as quote_count
               from suppliers s where s.id=any(%s) order by s.name""", (body.ids,),
        ).fetchall()
        if len(rows) != len(body.ids):
            raise HTTPException(404, "A selected supplier could not be found")
        return rows


@app.get("/api/suppliers/{supplier_id}")
def supplier_detail(supplier_id: UUID, user: User):
    require(user, BUYERS | {"approver"})
    with connection(user["org_id"]) as db:
        supplier = lookup(db, "select * from suppliers where id=%s", (supplier_id,), "Supplier")
        supplier["historical_quotes"] = db.execute(
            """select q.id,q.request_id,q.status,q.data,q.created_at,r.title,r.number
               from quotes q join requests r on (r.org_id,r.id)=(q.org_id,q.request_id)
               where q.supplier_id=%s order by q.created_at desc limit 50""", (supplier_id,),
        ).fetchall()
        return supplier


@app.post("/api/suppliers", status_code=201)
def create_supplier(body: SupplierInput, user: User):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        return db.execute(
            """insert into suppliers(org_id,name,category,email,contact,products,on_time_pct,rating,payment_days,active)
               values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning *""",
            (user["org_id"], body.name, body.category, body.email, body.contact, jsonb(body.products),
             body.on_time_pct, body.rating, body.payment_days, body.active),
        ).fetchone()


@app.patch("/api/suppliers/{supplier_id}")
def update_supplier(supplier_id: UUID, body: SupplierInput, user: User):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        lookup(db, "select id from suppliers where id=%s", (supplier_id,), "Supplier")
        return db.execute(
            """update suppliers set name=%s,category=%s,email=%s,contact=%s,products=%s,
               on_time_pct=%s,rating=%s,payment_days=%s,active=%s where id=%s returning *""",
            (body.name, body.category, body.email, body.contact, jsonb(body.products),
             body.on_time_pct, body.rating, body.payment_days, body.active, supplier_id),
        ).fetchone()


@app.get("/api/knowledge")
def knowledge_documents(user: User):
    require(user)
    with connection(user["org_id"]) as db:
        return db.execute(
            """select d.id,d.title,d.kind,d.filename,d.created_at,d.extraction_status,
                      (select count(*) from policy_chunks p where (p.org_id,p.document_id)=(d.org_id,d.id)) as chunks
               from documents d where d.request_id is null order by d.created_at desc limit 150""",
        ).fetchall()


@app.post("/api/knowledge", status_code=201)
def upload_knowledge(user: User, file: UploadFile = File(...),
                     kind: Literal["policy", "guideline", "historical_contract"] = Form(...),
                     title: str = Form("", max_length=160)):
    require(user, BUYERS)
    ai_admit(user)
    name, pages = read_upload(file)
    trace = Trace()
    try:
        with connection(user["org_id"]) as db:
            document = store_document(db, user, name, pages, kind, title=title.strip() or name)
            count = index_document(db, user["org_id"], document["id"], pages, trace)
            if kind != "historical_contract":
                db.execute("update organizations set policy_revision=policy_revision+1 where id=%s", (user["org_id"],))
            return {**document, "chunks": count}
    finally:
        save_trace(user, trace)


def ai_admit(user):
    require(user)
    with connection() as db:
        admit(db, f"ai:{user['org_id']}", 40)
        admit(db, f"ai:user:{user['id']}", 15)


def save_trace(user, trace):
    if trace.events:
        with connection(user["org_id"]) as db:
            trace.flush(db, user["org_id"])


@app.post("/api/knowledge/ask")
def ask_policy(body: Question, user: User):
    ai_admit(user)
    trace = Trace()
    try:
        with connection(user["org_id"]) as db:
            sources = search_policies(db, user["org_id"], body.question, trace)
            return cited_answer(body.question, sources, trace)
    finally:
        save_trace(user, trace)


@app.get("/api/ai/traces")
def traces(user: User, limit: int = Query(100, ge=1, le=200)):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        return {"mode": "openai" if config.LIVE else "demo", "model": config.MODEL if config.LIVE else "local fixture mode",
                "calls": db.execute(
                    """select public_id as id,workflow_id,operation,provider,model,latency_ms,
                              input_tokens,output_tokens,estimated_usd,error_code,created_at
                       from ai_traces order by id desc limit %s""", (limit,),
                ).fetchall()}


@app.post("/api/ai/assistant")
def assistant(body: Question, user: User):
    ai_admit(user)
    trace = Trace()
    try:
        with connection(user["org_id"]) as db:
            name, arguments = select_tool(body.question, trace)
            return {"tool": name, "result": dispatch(db, user, name, arguments, trace)}
    finally:
        save_trace(user, trace)


@app.post("/api/tools/{name}")
def run_tool(name: str, arguments: dict, user: User):
    ai_admit(user)
    trace = Trace()
    try:
        with connection(user["org_id"]) as db:
            return dispatch(db, user, name, arguments, trace)
    finally:
        save_trace(user, trace)


@app.get("/api/requests/{request_id}/order-preview")
def order_preview(request_id: UUID, user: User):
    with connection(user["org_id"]) as db:
        return preview_order(db, user, request_id)


@app.post("/api/requests/{request_id}/order-proposal", status_code=201)
def draft_order(request_id: UUID, user: User):
    with connection(user["org_id"]) as db:
        return propose(db, user, request_id)


class ReopenApproval(Payload):
    comment: Comment


@app.post("/api/requests/{request_id}/return-approved")
def return_approved(request_id: UUID, body: ReopenApproval, user: User):
    with connection(user["org_id"]) as db:
        return reopen_approved(db, user, request_id, body.comment)


@app.post("/api/order-proposals/{proposal_id}/confirm", status_code=201)
def confirm_order(proposal_id: UUID, user: User):
    with connection(user["org_id"]) as db:
        return issue(db, user, proposal_id)


@app.get("/api/orders")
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


@app.get("/api/orders/{order_id}")
def order_detail(order_id: UUID, user: User):
    require(user)
    with connection(user["org_id"]) as db:
        row = lookup(db, "select * from orders where id=%s", (order_id,), "Order")
        get_request(db, user, row["request_id"])
        return row


@app.patch("/api/orders/{order_id}")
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


@app.get("/api/settings")
def organization_settings(user: User):
    require(user, {"org_admin"})
    with connection(user["org_id"]) as db:
        return lookup(db, "select settings from organizations where id=%s", (user["org_id"],), "Organization")["settings"]


@app.put("/api/settings")
def edit_settings(body: Settings, user: User):
    require(user, {"org_admin"})
    with connection(user["org_id"]) as db:
        db.execute("update organizations set settings=%s where id=%s", (jsonb(body.model_dump()), user["org_id"]))
    return body


def insert_user(db, org_id, body, role):
    return db.execute(
        """insert into users(org_id,name,email,password_hash,role) values(%s,%s,%s,%s,%s)
           returning id,name,email,role,active""",
        (org_id, body.name, body.email.lower(), password_hash(body.password), role),
    ).fetchone()


@app.get("/api/members")
def members(user: User):
    require(user, {"org_admin"})
    with connection(user["org_id"]) as db:
        return db.execute("select id,name,email,role,active from users where org_id=%s order by name",
                          (user["org_id"],)).fetchall()


@app.post("/api/members", status_code=201)
def add_member(body: MemberInput, user: User):
    require(user, {"org_admin"})
    with connection(user["org_id"]) as db:
        return insert_user(db, user["org_id"], body, body.role)


class MemberUpdate(Payload):
    role: TenantRole
    active: bool


@app.patch("/api/members/{member_id}")
def update_member(member_id: UUID, body: MemberUpdate, user: User):
    require(user, {"org_admin"})
    if member_id == user["id"]:
        raise HTTPException(409, "Another organization administrator must change your membership")
    with connection(user["org_id"]) as db:
        member = db.execute(
            """update users set role=%s,active=%s where org_id=%s and id=%s returning id,name,email,role,active""",
            (body.role, body.active, user["org_id"], member_id),
        ).fetchone()
        if not member:
            raise HTTPException(404, "Member not found")
        db.execute("delete from sessions where user_id=%s", (member_id,))
        return member


@app.get("/api/platform/organizations")
def organizations(user: User):
    require(user, {"super_admin"})
    with connection() as db:
        return db.execute(
            """select o.id,o.name,o.slug,o.created_at,count(u.id) as members
               from organizations o left join users u on o.id=u.org_id group by o.id order by o.name""",
        ).fetchall()


@app.post("/api/platform/organizations", status_code=201)
def create_organization(body: OrganizationInput, user: User):
    require(user, {"super_admin"})
    with connection() as db:
        row = db.execute("insert into organizations(name,slug) values(%s,%s) returning id,name,slug",
                         (body.name, body.slug)).fetchone()
        return {**row, "admin": insert_user(db, row["id"], body.admin, "org_admin")}
