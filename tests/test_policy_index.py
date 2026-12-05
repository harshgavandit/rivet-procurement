import pytest

from rivet import knowledge_maintenance
from rivet.ai import AIError, embedding_space
from rivet.db import connection
from tests.test_postgres import client, pytestmark, roles


def test_policy_reindex_preserves_previous_entries_until_success(roles, monkeypatch):
    _, user = roles["admin"]
    org_id = user["org_id"]
    with connection(org_id) as db:
        document = db.execute(
            "select document_id,body from policy_chunks order by document_id,page,part limit 1",
        ).fetchone()
        db.execute("update policy_chunks set embedding_space='previous-space' where document_id=%s",
                   (document["document_id"],))

    def unavailable(*args):
        raise AIError("provider_unavailable", True)

    with monkeypatch.context() as patch:
        patch.setattr(knowledge_maintenance, "index_document", unavailable)
        with pytest.raises(AIError, match="provider_unavailable"):
            knowledge_maintenance.refresh_policy_index()
    with connection(org_id) as db:
        old = db.execute("select body,embedding_space from policy_chunks where document_id=%s",
                         (document["document_id"],)).fetchone()
    assert old["embedding_space"] == "previous-space" and old["body"] == document["body"]
    assert knowledge_maintenance.refresh_policy_index() == 1
    assert knowledge_maintenance.refresh_policy_index() == 0
    with connection(org_id) as db:
        new = db.execute("select body,embedding_space from policy_chunks where document_id=%s",
                         (document["document_id"],)).fetchone()
    assert new["embedding_space"] == embedding_space() and new["body"] == document["body"]
