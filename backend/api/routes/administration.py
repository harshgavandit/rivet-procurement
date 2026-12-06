from uuid import UUID

from fastapi import APIRouter, HTTPException

from backend.db import connection, jsonb
from backend.domain.models import MemberInput, OrganizationInput, Payload, Settings, TenantRole
from backend.services.auth import User, lookup, password_hash, require


router = APIRouter()


@router.get("/api/settings")
def organization_settings(user: User):
    require(user, {"org_admin"})
    with connection(user["org_id"]) as db:
        return lookup(db, "select settings from organizations where id=%s", (user["org_id"],), "Organization")["settings"]


@router.put("/api/settings")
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


@router.get("/api/members")
def members(user: User):
    require(user, {"org_admin"})
    with connection(user["org_id"]) as db:
        return db.execute("select id,name,email,role,active from users where org_id=%s order by name",
                          (user["org_id"],)).fetchall()


@router.post("/api/members", status_code=201)
def add_member(body: MemberInput, user: User):
    require(user, {"org_admin"})
    with connection(user["org_id"]) as db:
        return insert_user(db, user["org_id"], body, body.role)


class MemberUpdate(Payload):
    role: TenantRole
    active: bool


@router.patch("/api/members/{member_id}")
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


@router.get("/api/platform/organizations")
def organizations(user: User):
    require(user, {"super_admin"})
    with connection() as db:
        return db.execute(
            """select o.id,o.name,o.slug,o.created_at,count(u.id) as members
               from organizations o left join users u on o.id=u.org_id group by o.id order by o.name""",
        ).fetchall()


@router.post("/api/platform/organizations", status_code=201)
def create_organization(body: OrganizationInput, user: User):
    require(user, {"super_admin"})
    with connection() as db:
        row = db.execute("insert into organizations(name,slug) values(%s,%s) returning id,name,slug",
                         (body.name, body.slug)).fetchone()
        return {**row, "admin": insert_user(db, row["id"], body.admin, "org_admin")}
