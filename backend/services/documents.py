import re
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile
from pypdf import PdfReader

from backend.db import jsonb


MAX_BYTES = 2 * 1024 * 1024
MAX_CHARS = 30_000


def read_upload(upload: UploadFile):
    name = re.split(r"[/\\]", upload.filename or "")[-1][:180]
    extension = Path(name).suffix.lower()
    if extension not in {".txt", ".md", ".pdf"}:
        raise HTTPException(415, "Upload a PDF, TXT or Markdown document")
    raw = upload.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Documents must be 2 MB or smaller")
    try:
        if extension == ".pdf":
            if not raw.startswith(b"%PDF-"):
                raise ValueError()
            reader = PdfReader(BytesIO(raw))
            if reader.is_encrypted or len(reader.pages) > 35:
                raise ValueError()
            pages = [page.extract_text() or "" for page in reader.pages]
        else:
            pages = [raw.decode("utf-8-sig")]
    except Exception:
        raise HTTPException(422, "Upload a readable UTF-8 document or an unencrypted text PDF (up to 35 pages)") from None
    pages = [page.replace("\x00", "").replace("\r\n", "\n") for page in pages]
    if not any(page.strip() for page in pages) or sum(map(len, pages)) > MAX_CHARS:
        raise HTTPException(422, "Documents need selectable text and must contain at most 30,000 characters")
    return name, pages


def store_document(db, user, name, pages, kind, request_id=None, title=None):
    return db.execute(
        """insert into documents(org_id,request_id,kind,title,filename,pages,uploaded_by)
           values(%s,%s,%s,%s,%s,%s,%s) returning id,title,kind,filename,created_at""",
        (user["org_id"], request_id, kind, title or name, name, jsonb(pages), user["id"]),
    ).fetchone()
