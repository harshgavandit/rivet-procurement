from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field

from backend.db import connection, jsonb
from backend.db.search import like
from backend.domain.models import Payload, SupplierInput
from backend.services.auth import BUYERS, User, lookup, require


router = APIRouter()


@router.get("/api/suppliers")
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


@router.get("/api/suppliers/categories")
def supplier_categories(user: User):
    require(user, BUYERS | {"approver"})
    with connection(user["org_id"]) as db:
        return [row["category"] for row in db.execute("select distinct category from suppliers order by category")]


@router.post("/api/suppliers/compare")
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


@router.get("/api/suppliers/{supplier_id}")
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


@router.post("/api/suppliers", status_code=201)
def create_supplier(body: SupplierInput, user: User):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        return db.execute(
            """insert into suppliers(org_id,name,category,email,contact,products,on_time_pct,rating,payment_days,active)
               values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning *""",
            (user["org_id"], body.name, body.category, body.email, body.contact, jsonb(body.products),
             body.on_time_pct, body.rating, body.payment_days, body.active),
        ).fetchone()


@router.patch("/api/suppliers/{supplier_id}")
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
