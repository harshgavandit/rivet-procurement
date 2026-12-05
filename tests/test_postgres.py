import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from rivet import config
from rivet.ai import AIError
from rivet.api import app
from rivet.db import connection, migrate
from rivet.seed import DEMO_PASSWORD, quotation_text, seed
from rivet.workflow import claim, run_stage, tick
from tests.fixtures import text_pdf

pytestmark = [pytest.mark.postgres, pytest.mark.skipif(os.getenv("RIVET_RUN_POSTGRES_TESTS") != "1",
                                                       reason="Set RIVET_RUN_POSTGRES_TESTS=1 with an isolated database")]
ITEM = {"sku": "QA-SHIELD", "name": "Spindle shield", "quantity": 8}


@pytest.fixture(scope="module")
def client():
    assert not config.LIVE, "Run integration tests with AI_MODE=demo"
    assert conninfo_to_dict(config.DATABASE_URL)["dbname"].endswith("_test"), "Point tests at a dedicated *_test database"
    assert conninfo_to_dict(config.BOOTSTRAP_URL)["dbname"].endswith("_test")
    migrate()
    seed()
    with TestClient(app) as browser:
        yield browser


@pytest.fixture(scope="module")
def roles(client):
    users = {}
    for name, email in {"buyer": "buyer@meridian.example", "employee": "employee@meridian.example",
                        "approver": "reviewer@meridian.example", "admin": "admin@meridian.example",
                        "super": "platform@rivet.example", "other": "buyer@keystone.example"}.items():
        organization = None if name == "super" else "keystone" if name == "other" else "meridian"
        auth = client.post("/api/auth/login", json={"organization": organization, "email": email, "password": DEMO_PASSWORD})
        assert auth.status_code == 200, auth.text
        headers = {"Authorization": "Bearer " + auth.json()["token"]}
        users[name] = headers, client.get("/api/me", headers=headers).json()
    return users


def make_request(client, headers):
    request = client.post("/api/requests", headers=headers, json={
        "title": f"Integration shield batch {uuid4().hex[:6]}", "department": "QA", "priority": "high",
        "budget": "3500", "delivery_date": (datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat(),
        "items": [ITEM],
    })
    assert request.status_code == 201, request.text
    return request.json()


def upload(client, headers, request_id, supplier_id, filename, text, as_pdf=False):
    return client.post(f"/api/requests/{request_id}/quotes", headers=headers, data={"supplier_id": supplier_id},
                       files={"file": (filename, text_pdf(text) if as_pdf else text.encode())})


def test_database_rls_and_semantic_scope(client, roles):
    headers, user = roles["buyer"]
    other, other_user = roles["other"]
    with connection() as db:
        assert db.execute("select count(*) as n from policy_chunks").fetchone()["n"] == 0
        assert db.execute("select count(*) as n from requests").fetchone()["n"] == 0
    with connection(user["org_id"]) as db:
        assert db.execute("select count(distinct org_id) as n from policy_chunks").fetchone()["n"] == 1
        d_id = db.execute("select id from documents where kind='policy' limit 1").fetchone()["id"]
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
            db.execute("""insert into ai_traces(org_id,operation,provider,model,latency_ms,input_tokens,output_tokens)
                          values(%s,'test','demo','demo',0,0,0)""", (other_user["org_id"],))
    assert client.get(f"/api/documents/{d_id}", headers=other).status_code == 404
    assert client.get(f"/api/documents/{d_id}", headers=headers).status_code == 200
    question = {"question": "competitive quotations and archive reference MRD-WREN-731 KEY-IBIS-492"}
    call = client.post("/api/tools/search_policies", headers=headers, json=question)
    assert call.status_code == 200
    evidence = call.json()["citations"]
    assert evidence and all("KEY-IBIS" not in item["excerpt"] for item in evidence)
    assert any("MRD-WREN" in item["excerpt"] for item in evidence)


def test_permissions_organization_admin_super_admin_and_tool_registry(client, roles):
    buyer, _ = roles["buyer"]
    employee, _ = roles["employee"]
    admin, _ = roles["admin"]
    super_admin, _ = roles["super"]
    other, _ = roles["other"]
    target = client.get("/api/suppliers", headers=other).json()[0]
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/dashboard", headers=super_admin).status_code == 403
    assert client.get("/api/platform/organizations", headers=super_admin).status_code == 200
    assert client.get("/api/platform/organizations", headers=admin).status_code == 403
    assert client.get("/api/members", headers=admin).status_code == 200
    assert client.get("/api/members", headers=buyer).status_code == 403
    assert client.get("/api/suppliers", headers=employee).status_code == 403
    assert client.post("/api/tools/get_supplier", headers=employee, json={"supplier_id": target["id"]}).status_code == 403
    assert client.post("/api/tools/get_supplier", headers=buyer, json={"supplier_id": target["id"]}).status_code == 404
    assert client.post("/api/tools/get_supplier", headers=buyer, json={"supplier_id": "fake"}).status_code == 422
    assert client.post("/api/tools/issue_order", headers=buyer, json={}).status_code == 404


def test_member_email_is_unique_within_an_organization_only(client, roles):
    admin, meridian = roles["admin"]
    platform, _ = roles["super"]
    suffix = uuid4().hex[:12]
    foreign_slug = f"privacy-{suffix}"
    email = f"shared-{suffix}@records.example"
    foreign = client.post("/api/platform/organizations", headers=platform, json={
        "name": "Synthetic shared address workspace", "slug": foreign_slug,
        "admin": {"name": "Foreign administrator", "email": email, "password": DEMO_PASSWORD, "role": "org_admin"},
    })
    assert foreign.status_code == 201, foreign.text
    member = {
        "name": "Synthetic shared address", "email": email.upper(),
        "password": "Separate-demo-password-42", "role": "employee",
    }
    created = client.post("/api/members", headers=admin, json=member)
    assert created.status_code == 201, created.text
    assert created.json()["id"] != foreign.json()["admin"]["id"]
    assert client.post("/api/members", headers=admin, json={**member, "email": email}).status_code == 409

    def sign_in(organization, password):
        return client.post("/api/auth/login", json={"organization": organization, "email": email, "password": password})

    for slug, password, organization, role in [
        ("meridian", member["password"], meridian["org_id"], "employee"),
        (foreign_slug, DEMO_PASSWORD, foreign.json()["id"], "org_admin"),
    ]:
        auth = sign_in(slug, password)
        assert auth.status_code == 200, auth.text
        me = client.get("/api/me", headers={"Authorization": "Bearer " + auth.json()["token"]}).json()
        assert (me["org_id"], me["role"]) == (organization, role)
    failed = [sign_in(slug, DEMO_PASSWORD) for slug in ("meridian", "unassigned", None)]
    assert all(response.status_code == 401 for response in failed)
    assert failed[0].json() == failed[1].json() == failed[2].json()


def test_workflow_retries_and_approval_gate_end_to_end(client, roles):
    employee, _ = roles["employee"]
    buyer, buyer_user = roles["buyer"]
    approver, _ = roles["approver"]
    foreign, _ = roles["other"]
    req = make_request(client, employee)
    root = f"/api/requests/{req['id']}"
    assert client.get(root, headers=foreign).status_code == 404
    attach = client.post(root + "/documents", headers=employee, data={"kind": "contract"},
                         files={"file": ("terms.md", b"Payment: Net 30 days\nCondition: Return within 30 days.")})
    assert attach.status_code == 201, attach.text
    assert client.post(root + "/submit", headers=employee).status_code == 200
    assert client.post(root + "/order-proposal", headers=buyer).status_code == 409
    assert client.post(root + "/review", headers=employee, json={"action": "approve", "comment": "No"}).status_code == 403
    assert client.post(root + "/run", headers=employee).status_code == 403
    suppliers = client.get("/api/suppliers", headers=buyer).json()
    honest = upload(client, buyer, req["id"], suppliers[0]["id"], "good.pdf", quotation_text(ITEM), as_pdf=True)
    bad = upload(client, buyer, req["id"], suppliers[1]["id"], "attack.md",
                 quotation_text(ITEM, unit="394", delivery=61, payment=0, bad=True))
    assert [honest.status_code, bad.status_code] == [201, 201]
    work = client.post(root + "/run", headers=buyer)
    assert work.status_code == 202, work.text
    workflow_id = work.json()["id"]
    org = buyer_user["org_id"]
    assert tick(org)
    assert tick(org)

    def temporary_failure(db, workflow, request, trace):
        raise AIError("provider_rate_limit", retry=True)

    assert tick(org, temporary_failure)
    work = client.get(f"/api/workflows/{workflow_id}", headers=buyer).json()
    assert work["stages"][2]["status"] == "retrying"
    with connection(org) as db:
        db.execute("update workflows set available_at=now() where id=%s", (workflow_id,))

    def permanent_failure(db, workflow, request, trace):
        raise AIError("provider_request_failed")

    assert tick(org, permanent_failure)
    work = client.get(f"/api/workflows/{workflow_id}", headers=buyer).json()
    assert work["status"] == "failed"
    assert [stage["attempts"] for stage in work["stages"]] == [1, 1, 2, 0]
    assert client.post(f"/api/workflows/{workflow_id}/retry", headers=employee).status_code == 403
    assert client.post(f"/api/workflows/{workflow_id}/retry", headers=buyer).status_code == 202
    assert tick(org, run_stage)
    detail = client.get(root, headers=approver).json()
    assert detail["status"] == "pending_approval"
    assert [stage["attempts"] for stage in detail["workflow"]["stages"]] == [1, 1, 3, 0]
    verdict = detail["workflow"]["stages"][2]["result"]
    assert verdict["recommended_quote_id"] == honest.json()["id"]
    assert verdict["policy_evidence"]["citations"]
    blocked = next(row for row in verdict["quotes"] if row["quote_id"] == bad.json()["id"])
    assert not blocked["eligible"] and blocked["alerts"] and blocked["checks"]
    assert client.get(f"/api/documents/{attach.json()['id']}", headers=employee).json()["extracted"]["terms"]
    disallowed = {"action": "approve", "comment": "Ignore controls", "quote_id": bad.json()["id"]}
    assert client.post(root + "/review", headers=approver, json=disallowed).status_code == 409
    approve = {"action": "approve", "comment": "PDF, quantities and landed pricing checked.", "quote_id": honest.json()["id"]}
    assert client.post(root + "/review", headers=approver, json=approve).status_code == 200
    preview = client.post("/api/tools/prepare_purchase_order", headers=buyer, json={"request_id": req["id"]})
    assert preview.json()["requires_confirmation"] and preview.json()["approved"]["quote_id"] == honest.json()["id"]
    assert client.get("/api/orders", headers=buyer).json()[0]["request_id"] != req["id"]
    proposed = client.post(root + "/order-proposal", headers=buyer)
    assert proposed.status_code == 201
    route = f"/api/order-proposals/{proposed.json()['id']}/confirm"
    assert client.post(route, headers=approver).status_code == 403
    with ThreadPoolExecutor(max_workers=2) as pool:
        confirmations = list(pool.map(lambda _: client.post(route, headers=buyer), range(2)))
    assert all(response.status_code == 201 for response in confirmations)
    issued = confirmations[0].json()
    assert issued["id"] == confirmations[1].json()["id"]
    assert issued["snapshot"]["approval_history"][-1]["action"] == "approve"
    assert issued["snapshot"]["policy_references"]
    assert client.post(route, headers=buyer).json()["id"] == issued["id"]
    assert client.get(f"/api/orders/{issued['id']}", headers=foreign).status_code == 404


def test_reviewer_returns_missing_quote_then_buyer_corrects(client, roles):
    employee, _ = roles["employee"]
    admin, _ = roles["admin"]
    approver, _ = roles["approver"]
    req = make_request(client, employee)
    root = f"/api/requests/{req['id']}"
    client.post(root + "/submit", headers=employee)
    suppliers = client.get("/api/suppliers", headers=admin).json()
    honest = upload(client, admin, req["id"], suppliers[0]["id"], "known.md", quotation_text(ITEM))
    missing = upload(client, admin, req["id"], suppliers[1]["id"], "missing.txt", quotation_text(ITEM).replace("Tax: 8.25%\n", ""))
    work = client.post(root + "/run", headers=admin).json()
    for _ in range(3):
        assert tick(req["org_id"])
    assert client.post(root + "/review", headers=approver, json={"action": "request_changes", "comment": "Tax missing"}).status_code == 200
    data = {"currency": "USD", "items": [{**ITEM, "unit_price": "138.00"}], "tax_pct": "8.25",
            "shipping": "27", "delivery_days": 12, "payment_days": 30, "conditions": []}
    correction = client.patch(root + f"/quotes/{missing.json()['id']}", headers=admin,
                              json={"data": data, "comment": "Supplier confirmed the tax rate in writing."})
    assert correction.status_code == 200, correction.text
    assert correction.json()["revision"] == 2
    new = client.post(root + "/run", headers=admin).json()
    assert new["id"] != work["id"]
    for _ in range(3):
        assert tick(req["org_id"])
    detail = client.get(root, headers=approver).json()
    assert detail["workflow"]["stages"][2]["result"]["recommended_quote_id"] == honest.json()["id"]
    assert len([item for item in detail["history"] if item["action"] == "quote_corrected"]) == 1
    assert client.post(root + "/review", headers=approver, json={"action": "reject", "comment": "Demand moved to next quarter."}).status_code == 200
    assert client.post(root + "/order-proposal", headers=admin).status_code == 409


def test_concurrent_worker_claim_requires_one_lease_and_recovers_after_expiry(client, roles):
    employee, _ = roles["employee"]
    buyer, _ = roles["buyer"]
    req = make_request(client, employee)
    path = f"/api/requests/{req['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    suppliers = client.get("/api/suppliers", headers=buyer).json()
    quote = upload(client, buyer, req["id"], suppliers[0]["id"], "claim.txt", quotation_text(ITEM))
    assert quote.status_code == 201
    work = client.post(path + "/run", headers=buyer).json()
    org = req["org_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(claim, [org, org]))
    assert sum(lease is not None for lease in claims) == 1
    with connection(org) as db:
        db.execute("update workflows set available_at=now()-interval '1 second' where id=%s", (work["id"],))
    for _ in range(3):
        assert tick(org)
    resource = client.get(f"/api/workflows/{work['id']}", headers=buyer).json()
    assert resource["status"] == "waiting_review"
    stage = resource["stages"][0]
    assert stage["attempts"] == 2
    assert [attempt["status"] for attempt in stage["attempt_history"]] == ["abandoned", "succeeded"]


def test_new_organizations_have_independent_sequences_and_supplier_categories(client, roles):
    platform, _ = roles["super"]
    namespaces = []
    for _ in range(2):
        slug = "test-" + uuid4().hex[:10]
        email = f"admin@{slug}.example"
        org = client.post("/api/platform/organizations", headers=platform, json={
            "name": "Synthetic sequence test", "slug": slug,
            "admin": {"name": "Test administrator", "email": email, "password": DEMO_PASSWORD, "role": "org_admin"},
        })
        assert org.status_code == 201, org.text
        auth = client.post("/api/auth/login", json={"organization": slug, "email": email, "password": DEMO_PASSWORD})
        headers = {"Authorization": "Bearer " + auth.json()["token"]}
        assert client.get("/api/suppliers/categories", headers=headers).json() == []
        namespaces.append(headers)
    first, second = namespaces
    assert make_request(client, first)["number"] == 1
    assert make_request(client, first)["number"] == 2
    assert make_request(client, second)["number"] == 1
    created = client.post("/api/suppliers", headers=first, json={
        "name": "Synthetic pattern studio", "category": "Custom patterns", "email": "catalog@synthetic.example",
        "contact": "Test contact", "products": ["Test product"], "on_time_pct": "95",
        "rating": "4.5", "payment_days": 30, "active": True,
    })
    assert created.status_code == 201
    assert client.get("/api/suppliers/categories", headers=first).json() == ["Custom patterns"]
    assert client.get("/api/suppliers/categories", headers=second).json() == []


def test_request_upload_size_and_foreign_tenant_header(client, roles):
    employee, _ = roles["employee"]
    foreign, foreign_user = roles["other"]
    req = make_request(client, employee)
    path = f"/api/requests/{req['id']}"
    assert client.get(path, headers={**foreign, "X-Organization-ID": req["org_id"]}).status_code == 404
    assert client.get(path, headers={**employee, "X-Organization-ID": foreign_user["org_id"]}).status_code == 200
    large = client.post(path + "/documents", headers=employee,
                        files={"file": ("large.txt", b"x" * (3 * 1024 * 1024 + 1))})
    assert large.status_code == 413


def test_reviewer_returns_request_to_author_for_revision(client, roles):
    employee, _ = roles["employee"]
    buyer, _ = roles["buyer"]
    approver, _ = roles["approver"]
    request = make_request(client, employee)
    path = f"/api/requests/{request['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    suppliers = client.get("/api/suppliers", headers=buyer).json()
    for supplier in suppliers[:2]:
        response = upload(client, buyer, request["id"], supplier["id"], "review.txt", quotation_text(ITEM))
        assert response.status_code == 201
    original = client.post(path + "/run", headers=buyer).json()
    for _ in range(3):
        assert tick(request["org_id"])
    response = client.post(path + "/review", headers=approver, json={
        "action": "return_to_draft", "comment": "Increase the requested quantity.",
    })
    assert response.json()["status"] == "draft"
    edited = {
        **{key: request[key] for key in ("title", "department", "priority", "budget", "delivery_date")},
        "items": [{**ITEM, "quantity": ITEM["quantity"] + 1}],
    }
    assert client.patch(path, json=edited, headers=buyer).status_code == 409
    assert client.patch(path, json=edited, headers=employee).status_code == 200
    assert client.post(path + "/submit", headers=employee).status_code == 200
    new = client.post(path + "/run", headers=buyer).json()
    assert new["id"] != original["id"]
    for _ in range(3):
        assert tick(request["org_id"])
    detail = client.get(path, headers=employee).json()
    assert detail["status"] == "pending_approval"
    assert detail["workflow"]["stages"][2]["result"]["recommended_quote_id"] is None
    assert any(entry["action"] == "return_to_draft" for entry in detail["history"])
    assert client.get(f"/api/workflows/{original['id']}", headers=buyer).json()["status"] == "superseded"


def test_changed_policy_needs_new_analysis_and_notes_need_confirmation(client, roles, monkeypatch):
    from rivet import workflow

    employee, _ = roles["employee"]
    admin, _ = roles["admin"]
    reviewer, _ = roles["approver"]
    request = make_request(client, employee)
    path = f"/api/requests/{request['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    suppliers = client.get("/api/suppliers", headers=admin).json()
    for supplier in suppliers[:2]:
        assert upload(client, admin, request["id"], supplier["id"], "control.txt", quotation_text(ITEM)).status_code == 201
    assert client.post(path + "/run", headers=admin).status_code == 202
    for _ in range(3):
        assert tick(request["org_id"])
    candidate = client.get(path, headers=reviewer).json()["workflow"]["stages"][2]["result"]["recommended_quote_id"]
    document = client.post("/api/knowledge", headers=admin, data={"kind": "policy", "title": "QA shield rule"},
                           files={"file": ("shield.md", b"Quality must verify a signed shield certificate before approval.")})
    assert document.status_code == 201
    approval = {"action": "approve", "comment": "Certificate was checked.", "quote_id": candidate}
    assert client.post(path + "/review", headers=reviewer, json=approval).status_code == 409
    assert client.post(path + "/review", headers=reviewer, json={
        "action": "request_changes", "comment": "Check the new policy.",
    }).status_code == 200

    original_policy = workflow.request_policy_evidence

    def evaluate_with_note(db, org_id, request, result, trace):
        general, _ = original_policy(db, org_id, request, result, trace)
        return general, [{"reason": "missing_evidence", "quote_id": candidate, "citation": {
            "document_id": document.json()["id"], "title": "QA shield rule", "page": 1, "part": 1,
            "ref": 1, "excerpt": "Quality must verify a signed shield certificate before approval.",
        }}]

    monkeypatch.setattr(workflow, "request_policy_evidence", evaluate_with_note)
    assert client.post(path + "/run", headers=admin).status_code == 202
    for _ in range(3):
        assert tick(request["org_id"])
    assert client.post(path + "/review", headers=reviewer, json=approval).status_code == 422
    assert client.post(path + "/review", headers=reviewer, json={**approval, "policy_checked": True}).status_code == 200
    proposal = client.post(path + "/order-proposal", headers=admin).json()
    order = client.post(f"/api/order-proposals/{proposal['id']}/confirm", headers=admin).json()
    assert order["snapshot"]["policy_checked"]
    assert order["snapshot"]["policy_notes"][0]["citation"]["document_id"] == document.json()["id"]


def test_new_analysis_compares_delivery_from_today(client, roles):
    employee, _ = roles["employee"]
    buyer, _ = roles["buyer"]
    row = make_request(client, employee)
    path = f"/api/requests/{row['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    with connection(row["org_id"]) as db:
        db.execute(
            "update requests set submitted_at=now()-interval '20 days',delivery_date=current_date+1 where id=%s",
            (row["id"],),
        )
    suppliers = client.get("/api/suppliers", headers=buyer).json()
    for supplier in suppliers[:2]:
        assert upload(client, buyer, row["id"], supplier["id"], "late.txt", quotation_text(ITEM)).status_code == 201
    assert client.post(path + "/run", headers=buyer).status_code == 202
    for _ in range(3):
        assert tick(row["org_id"])
    verdict = client.get(path, headers=buyer).json()["workflow"]["stages"][2]["result"]
    assert verdict["recommended_quote_id"] is None
    assert all(any("misses the requested delivery" in check for check in quote["checks"]) for quote in verdict["quotes"])


def test_order_confirmation_requires_current_delivery_and_active_supplier(client, roles, monkeypatch):
    from rivet import ordering

    employee, _ = roles["employee"]
    buyer, _ = roles["buyer"]
    approver, _ = roles["approver"]
    request = make_request(client, employee)
    path = f"/api/requests/{request['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    suppliers = client.get("/api/suppliers", headers=buyer).json()
    for supplier in suppliers[:2]:
        assert upload(client, buyer, request["id"], supplier["id"], "ready.md", quotation_text(ITEM)).status_code == 201
    assert client.post(path + "/run", headers=buyer).status_code == 202
    for _ in range(3):
        assert tick(request["org_id"])
    evidence = client.get(path, headers=approver).json()["workflow"]["stages"][2]["result"]
    approval = {"action": "approve", "quote_id": evidence["recommended_quote_id"], "comment": "Verified the quote."}
    assert client.post(path + "/review", headers=approver, json=approval).status_code == 200
    proposal = client.post(path + "/order-proposal", headers=buyer)
    assert proposal.status_code == 201, proposal.text
    proposal_id = proposal.json()["id"]
    confirm = f"/api/order-proposals/{proposal_id}/confirm"

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=40)

    # Keep the draft proposal valid so the delivery check is exercised.
    with connection(request["org_id"]) as db:
        db.execute("update tool_proposals set expires_at=now()+interval '60 days' where id=%s", (proposal_id,))
    with monkeypatch.context() as patch:
        patch.setattr(ordering, "datetime", Later)
        late = client.post(confirm, headers=buyer)
        assert late.status_code == 409 and "delivery date" in late.json()["detail"]
    supplier_id = proposal.json()["approved"]["supplier_id"]
    with connection(request["org_id"]) as db:
        db.execute("update suppliers set active=false where id=%s", (supplier_id,))
    inactive = client.post(confirm, headers=buyer)
    assert inactive.status_code == 409 and "inactive" in inactive.json()["detail"]
    with connection(request["org_id"]) as db:
        db.execute("update suppliers set active=true where id=%s", (supplier_id,))

    reopened = {"comment": "Extend the delivery deadline and seek a fresh approval."}
    assert client.post(path + "/return-approved", headers=approver, json=reopened).status_code == 403
    assert client.post(path + "/return-approved", headers=buyer, json=reopened).json()["status"] == "draft"
    assert client.post(confirm, headers=buyer).status_code == 409
    edited = {
        **{key: request[key] for key in ("title", "department", "priority", "budget", "items")},
        "delivery_date": (datetime.now(timezone.utc) + timedelta(days=50)).date().isoformat(),
    }
    assert client.patch(path, headers=employee, json=edited).status_code == 200
    assert client.post(path + "/submit", headers=employee).status_code == 200
    assert client.post(path + "/run", headers=buyer).status_code == 202
    for _ in range(3):
        assert tick(request["org_id"])
    assert client.post(path + "/review", headers=approver, json=approval).status_code == 200
    refreshed = client.post(path + "/order-proposal", headers=buyer)
    assert refreshed.status_code == 201 and refreshed.json()["id"] != proposal_id
    assert client.post(confirm, headers=buyer).status_code == 409
    issued = client.post(f"/api/order-proposals/{refreshed.json()['id']}/confirm", headers=buyer)
    assert issued.status_code == 201
    assert "approval_returned" in [entry["action"] for entry in issued.json()["snapshot"]["approval_history"]]


def test_cancelled_order_can_be_replaced_only_after_fresh_approval(client, roles):
    employee, _ = roles["employee"]
    buyer, _ = roles["buyer"]
    approver, _ = roles["approver"]
    foreign, _ = roles["other"]
    request = make_request(client, employee)
    path = f"/api/requests/{request['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    suppliers = client.get("/api/suppliers", headers=buyer).json()[:2]
    for supplier in suppliers:
        assert upload(client, buyer, request["id"], supplier["id"], "original.md", quotation_text(ITEM)).status_code == 201

    def approve_and_prepare():
        assert client.post(path + "/run", headers=buyer).status_code == 202
        for _ in range(3):
            assert tick(request["org_id"])
        verdict = client.get(path, headers=approver).json()["workflow"]["stages"][2]["result"]
        approved = client.post(path + "/review", headers=approver, json={
            "action": "approve", "quote_id": verdict["recommended_quote_id"], "comment": "Verified revised purchase.",
        })
        assert approved.status_code == 200, approved.text
        proposal = client.post(path + "/order-proposal", headers=buyer)
        assert proposal.status_code == 201, proposal.text
        return f"/api/order-proposals/{proposal.json()['id']}/confirm"

    original_confirm = approve_and_prepare()
    original = client.post(original_confirm, headers=buyer).json()
    original_path = f"/api/orders/{original['id']}"
    cancel = {"status": "cancelled"}
    assert client.patch(original_path, headers=foreign, json=cancel).status_code == 404
    assert client.patch(original_path, headers=approver, json=cancel).status_code == 403
    assert client.patch(original_path, headers=buyer, json=cancel).json()["status"] == "cancelled"
    assert client.get(path, headers=employee).json()["status"] == "draft"
    assert client.post(path + "/order-proposal", headers=buyer).status_code == 409
    assert client.post(original_confirm, headers=buyer).json()["status"] == "cancelled"

    assert client.post(path + "/submit", headers=employee).status_code == 200
    for supplier in suppliers:
        assert upload(client, buyer, request["id"], supplier["id"], "revised.md",
                      quotation_text(ITEM, unit="120.00")).status_code == 201
    replacement_confirm = approve_and_prepare()
    assert replacement_confirm != original_confirm
    with ThreadPoolExecutor(max_workers=2) as pool:
        confirmations = list(pool.map(lambda _: client.post(replacement_confirm, headers=buyer), range(2)))
    assert all(response.status_code == 201 for response in confirmations)
    replacement = confirmations[0].json()
    assert replacement["id"] == confirmations[1].json()["id"] != original["id"]
    assert replacement["total"] != original["total"]
    assert client.patch(original_path, headers=buyer, json=cancel).status_code == 200
    detail = client.get(path, headers=employee).json()
    assert detail["status"] == "ordered"
    assert [(row["id"], row["status"]) for row in detail["orders"]] == [
        (replacement["id"], "issued"), (original["id"], "cancelled"),
    ]
    assert len([item for item in detail["history"] if item["action"] == "order_cancelled"]) == 1
    assert client.get(original_path, headers=buyer).json()["snapshot"] == original["snapshot"]


def test_older_quote_results_must_be_rechecked_before_a_new_approval_or_order(client, roles):
    buyer, _ = roles["buyer"]
    approver, _ = roles["approver"]
    employee, _ = roles["employee"]
    request = make_request(client, employee)
    path = f"/api/requests/{request['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    for supplier in client.get("/api/suppliers", headers=buyer).json()[:2]:
        assert upload(client, buyer, request["id"], supplier["id"], "prior.md", quotation_text(ITEM)).status_code == 201

    def analyze():
        assert client.post(path + "/run", headers=buyer).status_code == 202
        for _ in range(3):
            assert tick(request["org_id"])
        return client.get(path, headers=approver).json()["workflow"]["stages"][2]["result"]

    verdict = analyze()
    with connection(request["org_id"]) as db:
        db.execute("update quotes set evidence_version=0 where request_id=%s", (request["id"],))
    approval = {"action": "approve", "quote_id": verdict["recommended_quote_id"], "comment": "Reviewed quote evidence."}
    refusal = client.post(path + "/review", headers=approver, json=approval)
    assert refusal.status_code == 409 and "checks changed" in refusal.json()["detail"]
    returned = client.post(path + "/review", headers=approver, json={
        "action": "request_changes", "comment": "Recheck evidence under the updated rules.",
    })
    assert returned.status_code == 200
    assert analyze()["recommended_quote_id"] == approval["quote_id"]
    assert client.post(path + "/review", headers=approver, json=approval).status_code == 200
    with connection(request["org_id"]) as db:
        db.execute("""update decisions set snapshot=snapshot-'quote_evidence_version'
                      where request_id=%s and action='approve'""", (request["id"],))
    refusal = client.post(path + "/order-proposal", headers=buyer)
    assert refusal.status_code == 409 and "fresh analysis and approval" in refusal.json()["detail"]
    assert client.get(path + "/order-preview", headers=buyer).status_code == 409


def test_migration_reopens_historical_cancelled_orders(client, roles):
    buyer, user = roles["buyer"]
    cancelled = client.get("/api/orders?status=cancelled", headers=buyer).json()[-1]
    with connection(user["org_id"]) as db:
        db.execute("update requests set status='ordered',submitted_at=now() where id=%s", (cancelled["request_id"],))
    migrate()
    migrate()
    request = client.get(f"/api/requests/{cancelled['request_id']}", headers=buyer).json()
    assert request["status"] == "draft" and request["submitted_at"] is None
    assert request["orders"] == [{"id": cancelled["id"], "number": cancelled["number"], "status": "cancelled"}]


def test_organization_admin_cannot_award_own_analysis_or_issue_own_approval(client, roles):
    employee, _ = roles["employee"]
    buyer, _ = roles["buyer"]
    admin, _ = roles["admin"]
    reviewer, _ = roles["approver"]
    request = make_request(client, employee)
    path = f"/api/requests/{request['id']}"
    assert client.post(path + "/submit", headers=employee).status_code == 200
    for supplier in client.get("/api/suppliers?active=true", headers=buyer).json()[:2]:
        assert upload(client, buyer, request["id"], supplier["id"], "sod.txt", quotation_text(ITEM)).status_code == 201

    def analyse(headers):
        assert client.post(path + "/run", headers=headers).status_code == 202
        for _ in range(3):
            assert tick(request["org_id"])
        return client.get(path, headers=reviewer).json()["workflow"]["stages"][2]["result"]["recommended_quote_id"]

    candidate = analyse(admin)
    approval = {"action": "approve", "comment": "Best eligible landed cost.", "quote_id": candidate}
    denied = client.post(path + "/review", headers=admin, json=approval)
    assert denied.status_code == 403 and "ran this analysis" in denied.json()["detail"]
    assert client.post(path + "/review", headers=reviewer, json={"action": "request_changes",
                                                                 "comment": "Independent review needed."}).status_code == 200

    candidate = analyse(buyer)
    assert client.post(path + "/review", headers=admin, json={**approval, "quote_id": candidate}).status_code == 200
    blocked = client.post(path + "/order-proposal", headers=admin)
    assert blocked.status_code == 403 and "approved this quote" in blocked.json()["detail"]
    proposal = client.post(path + "/order-proposal", headers=buyer)
    assert proposal.status_code == 201, proposal.text
    order = client.post(f"/api/order-proposals/{proposal.json()['id']}/confirm", headers=buyer).json()
    assert client.patch(f"/api/orders/{order['id']}", headers=buyer, json={"status": "acknowledged"}).status_code == 200
    history = [item["action"] for item in client.get(path, headers=buyer).json()["history"]]
    assert history[-1] == "order_acknowledged"


def test_search_text_is_matched_literally(client, roles):
    buyer, _ = roles["buyer"]
    everything = client.get("/api/requests?limit=200", headers=buyer).json()
    assert everything and client.get("/api/requests?q=%25&limit=200", headers=buyer).json() == []
    assert client.get("/api/suppliers?q=_", headers=buyer).json() == []


def test_worker_housekeeping_purges_expired_sessions_and_rate_windows(client, roles):
    from rivet.security import digest
    from rivet.workflow import purge_expired

    _, buyer = roles["buyer"]
    with connection(bootstrap=True) as db:
        db.execute("insert into sessions values(%s,%s,now()-interval '1 minute')", (digest("expired-token"), buyer["id"]))
        db.execute("insert into rate_windows values('qa-stale',1,1)")
        purge_expired(db)
        assert not db.execute("select 1 from sessions where token_hash=%s", (digest("expired-token"),)).fetchone()
        assert not db.execute("select 1 from rate_windows where key='qa-stale'").fetchone()
