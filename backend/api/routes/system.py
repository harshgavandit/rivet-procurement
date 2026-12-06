from fastapi import APIRouter, HTTPException, Request

from backend import config
from backend.db import connection
from backend.domain.models import Login
from backend.services.auth import User, login, require


router = APIRouter()


@router.get("/api/health")
def health():
    with connection() as db:
        actual = db.execute("select extversion from pg_extension where extname='vector'").fetchone()
    if not actual:
        raise HTTPException(503, "The vector extension is not ready")
    return {"status": "ready", "vector": actual["extversion"]}


@router.post("/api/auth/login")
def sign_in(body: Login, request: Request):
    return login(body, request)


@router.post("/api/auth/logout")
def sign_out(user: User):
    with connection() as db:
        db.execute("delete from sessions where token_hash=%s", (user["token_hash"],))
    return {"ok": True}


@router.get("/api/me")
def me(user: User):
    return {key: value for key, value in user.items() if key != "token_hash"}


@router.get("/api/dashboard")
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
