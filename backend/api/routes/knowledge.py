from typing import Literal

from fastapi import APIRouter, File, Form, UploadFile

from backend.ai.client import Trace
from backend.api.dependencies import ai_admit, save_trace
from backend.db import connection
from backend.domain.models import Question
from backend.services.auth import BUYERS, User, require
from backend.services.documents import read_upload, store_document
from backend.services.knowledge import cited_answer, index_document, search_policies


router = APIRouter()


@router.get("/api/knowledge")
def knowledge_documents(user: User):
    require(user)
    with connection(user["org_id"]) as db:
        return db.execute(
            """select d.id,d.title,d.kind,d.filename,d.created_at,d.extraction_status,
                      (select count(*) from policy_chunks p where (p.org_id,p.document_id)=(d.org_id,d.id)) as chunks
               from documents d where d.request_id is null order by d.created_at desc limit 150""",
        ).fetchall()


@router.post("/api/knowledge", status_code=201)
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


@router.post("/api/knowledge/ask")
def ask_policy(body: Question, user: User):
    ai_admit(user)
    trace = Trace()
    try:
        with connection(user["org_id"]) as db:
            sources = search_policies(db, user["org_id"], body.question, trace)
            return cited_answer(body.question, sources, trace)
    finally:
        save_trace(user, trace)
