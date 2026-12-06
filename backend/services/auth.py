import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.db import connection
from backend.domain.models import Login

BUYERS = {"manager", "org_admin"}
REVIEWERS = {"approver", "org_admin"}
TENANT_ROLES = BUYERS | REVIEWERS | {"employee"}
HASH_ROUNDS = 600_000
bearer = HTTPBearer(auto_error=False)


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), HASH_ROUNDS)
    return f"{salt}:{hashed.hex()}"


def admit(db, key, limit, seconds=60):
    window = int(time.time()) // seconds
    result = db.execute(
        """insert into rate_windows values (%s,%s,1) on conflict(key,bucket)
           do update set hits=rate_windows.hits+1 returning hits""", (key, window),
    ).fetchone()
    if result["hits"] > limit:
        raise HTTPException(429, "Rate limit reached. Try again shortly.",
                            headers={"Retry-After": str(seconds - int(time.time()) % seconds)})


def login(body: Login, request: Request):
    email = body.email.lower()
    organization = body.organization
    login_key = digest(f"{organization or ''}:{email}")
    ip = request.client.host if request.client else "local"
    with connection() as db:
        admit(db, f"ip:{digest(ip)}", 60)
        admit(db, f"login:{login_key}", 12)
    with connection() as db:
        if organization is None:
            user = db.execute(
                "select * from users where org_id is null and lower(email)=%s and active", (email,),
            ).fetchone()
        else:
            user = db.execute(
                """select u.* from users u join organizations o on o.id=u.org_id
                   where o.slug=%s and lower(u.email)=%s and u.active""", (organization, email),
            ).fetchone()
        stored = user["password_hash"] if user else f"{'0' * 32}:{'0' * 64}"
        if not hmac.compare_digest(password_hash(body.password, stored.split(":")[0]), stored) or not user:
            raise HTTPException(401, "Organization, email or password is incorrect")
        token = secrets.token_urlsafe(32)
        db.execute("insert into sessions values(%s,%s,%s)",
                   (digest(token), user["id"], datetime.now(timezone.utc) + timedelta(hours=8)))
        return {"token": token}


def current_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if not credentials or len(credentials.credentials) > 200:
        raise HTTPException(401, "Sign in to continue", headers={"WWW-Authenticate": "Bearer"})
    key = digest(credentials.credentials)
    with connection() as db:
        user = db.execute(
            """select u.id,u.org_id,u.email,u.name,u.role,o.name as organization
               from sessions s join users u on s.user_id=u.id left join organizations o on u.org_id=o.id
               where s.token_hash=%s and s.expires_at>now() and u.active""", (key,),
        ).fetchone()
    if not user:
        raise HTTPException(401, "Session expired. Sign in again.", headers={"WWW-Authenticate": "Bearer"})
    return {**user, "token_hash": key}


User = Annotated[dict, Depends(current_user)]


def require(user, roles=TENANT_ROLES):
    if user["role"] not in roles:
        raise HTTPException(403, "Your role does not allow this action")


def get_request(db, user, request_id, *, lock=False):
    row = db.execute(
        "select * from requests where id=%s" + (" for update" if lock else ""), (request_id,),
    ).fetchone()
    if not row or (user["role"] == "employee" and row["owner_id"] != user["id"]):
        raise HTTPException(404, "Purchase request not found")
    return row


def lookup(db, query, args, label):
    row = db.execute(query, args).fetchone()
    if row is None:
        raise HTTPException(404, f"{label} not found")
    return row
