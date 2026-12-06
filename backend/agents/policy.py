import json
import re
from typing import Literal

from backend import config
from backend.ai.evidence import EXTRACTION_RULES, EvidenceModel
from backend.services.knowledge import Citation, cited_answer, resolve_citation, search_policies


class PolicyNote(Citation):
    quote_id: str | None
    reason: Literal["missing_evidence", "possible_conflict"]


class PolicyNotes(EvidenceModel):
    notes: list[PolicyNote]


def request_policy_evidence(db, org_id, request, verdict, trace):
    general_question = "What are the competitive quote, budget, delivery and payment requirements for purchase approval?"
    kinds = ["policy", "guideline"]
    general_sources = search_policies(db, org_id, general_question, trace, kinds=kinds)
    general = cited_answer(general_question, general_sources, trace)
    if not config.LIVE:
        return general, []

    quotes = [{
        key: quote[key] for key in ("quote_id", "pricing", "delivery_days", "payment_days") if key in quote
    } for quote in verdict["quotes"] if quote["eligible"]]
    if not quotes:
        return general, []

    # Keep search tied to the requested products and department. The lexical
    # query gives an exact product or department name a chance to surface.
    labels = [request["title"], request["department"]]
    for item in request["items"][:10]:
        labels.extend((item["name"], item["sku"]))
    search_text = " ".join(labels)[:1200]
    keyword_query = " OR ".join('"' + re.sub(r"[^\w -]", " ", label)[:120].strip() + '"' for label in labels)
    specific = search_policies(db, org_id, "Purchase approval requirements for " + search_text,
                               trace, keyword_query=keyword_query, kinds=kinds)
    if not specific:
        return general, []
    attachments = db.execute(
        """select kind,extracted from documents where request_id=%s and kind in ('supporting','contract')
           and extraction_status='extracted' order by created_at limit 5""", (request["id"],),
    ).fetchall()
    model = trace.structured(
        "request_policy_assessment",
        EXTRACTION_RULES + " Identify only explicit pre-purchase rules specific to this department, item or supplier "
        "that may conflict with the eligible quote or require evidence missing from the request. Ignore general "
        "controls for quote counts, budget, delivery, minimum payment and tax, which the application already checks, "
        "unless the passage sets a different, explicitly more specific condition. Ignore post-delivery and receiving "
        "tasks. Do not assume every policy applies. Use quote_id only for an affected supplied quote ID, or null for "
        "a request-wide requirement. Copy a complete relevant sentence verbatim. Return no notes when nothing applies.",
        json.dumps({
            "request": {"title": request["title"], "department": request["department"], "items": request["items"],
                        "budget": str(request["budget"]), "delivery_date": str(request["delivery_date"])},
            "eligible_quotes": quotes, "attachment_facts": attachments, "policy_passages": [
                {"ref": passage["ref"], "excerpt": passage["excerpt"]} for passage in specific
            ],
        }), PolicyNotes,
    )
    allowed = {passage["ref"]: passage for passage in specific}
    quote_ids = {quote["quote_id"] for quote in quotes}
    notes = []
    keys = set()
    for item in model.notes[:8]:
        if item.quote_id is not None and item.quote_id not in quote_ids:
            continue
        citation = resolve_citation(item, allowed)
        if not citation:
            continue
        key = (citation["document_id"], citation["page"], item.excerpt, item.quote_id)
        if key not in keys:
            keys.add(key)
            notes.append({"reason": item.reason, "quote_id": item.quote_id, "citation": citation})
    return general, notes
