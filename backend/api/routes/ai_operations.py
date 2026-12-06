from fastapi import APIRouter, Query

from backend import config
from backend.ai.client import Trace
from backend.ai.tools import dispatch, select_tool
from backend.api.dependencies import ai_admit, save_trace
from backend.db import connection
from backend.domain.models import Question
from backend.services.auth import BUYERS, User, require


router = APIRouter()


@router.get("/api/ai/traces")
def traces(user: User, limit: int = Query(100, ge=1, le=200)):
    require(user, BUYERS)
    with connection(user["org_id"]) as db:
        return {"mode": "openai" if config.LIVE else "demo", "model": config.MODEL if config.LIVE else "local fixture mode",
                "calls": db.execute(
                    """select public_id as id,workflow_id,operation,provider,model,latency_ms,
                              input_tokens,output_tokens,estimated_usd,error_code,created_at
                       from ai_traces order by id desc limit %s""", (limit,),
                ).fetchall()}


@router.post("/api/ai/assistant")
def assistant(body: Question, user: User):
    ai_admit(user)
    trace = Trace()
    try:
        with connection(user["org_id"]) as db:
            name, arguments = select_tool(body.question, trace)
            return {"tool": name, "result": dispatch(db, user, name, arguments, trace)}
    finally:
        save_trace(user, trace)


@router.post("/api/tools/{name}")
def run_tool(name: str, arguments: dict, user: User):
    ai_admit(user)
    trace = Trace()
    try:
        with connection(user["org_id"]) as db:
            return dispatch(db, user, name, arguments, trace)
    finally:
        save_trace(user, trace)
