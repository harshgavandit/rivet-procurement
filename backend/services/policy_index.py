"""Keep existing policy search entries compatible with the configured AI mode."""

from backend.ai.client import AIError, Trace, embedding_space
from backend.db import connection
from backend.services.knowledge import index_document


def refresh_policy_index():
    with connection() as db:
        organizations = db.execute("select id from organizations").fetchall()
    target = embedding_space()
    refreshed = 0
    for organization in organizations:
        org_id = organization["id"]
        with connection(org_id) as db:
            documents = db.execute(
                "select distinct document_id from policy_chunks where embedding_space<>%s", (target,),
            ).fetchall()
        for document in documents:
            document_id = document["document_id"]
            trace = Trace()
            try:
                with connection(org_id) as db:
                    row = db.execute(
                        """select d.pages from documents d where d.id=%s and exists (
                               select 1 from policy_chunks c where (c.org_id,c.document_id)=(d.org_id,d.id)
                               and c.embedding_space<>%s
                           ) for update of d""", (document_id, target),
                    ).fetchone()
                    if not row:
                        continue
                    db.execute("delete from policy_chunks where document_id=%s", (document_id,))
                    index_document(db, org_id, document_id, row["pages"], trace)
                    trace.flush(db, org_id)
                refreshed += 1
            except AIError:
                with connection(org_id) as db:
                    trace.flush(db, org_id)
                raise
    return refreshed
