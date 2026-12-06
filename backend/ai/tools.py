import json
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError

from backend import config
from backend.ai.client import CLIENT, REASONING
from backend.services.knowledge import search_policies
from backend.domain.models import Payload, Question
from backend.services.ordering import preview_order
from backend.services.auth import BUYERS, lookup, require


class SupplierTool(Payload):
    supplier_id: UUID


class DraftTool(Payload):
    request_id: UUID


REGISTRY = {
    "get_supplier": (SupplierTool, "Read an authorized supplier profile using a supplied UUID."),
    "search_policies": (Question, "Retrieve cited policies from the current organization."),
    "prepare_purchase_order": (DraftTool, "Read a draft preview for an already approved request. Does not issue an order."),
}


def definitions():
    return [{"type": "function", "name": name, "description": description,
             "parameters": schema.model_json_schema(), "strict": True}
            for name, (schema, description) in REGISTRY.items()]


def dispatch(db, user, name, arguments, trace):
    require(user)
    if name not in REGISTRY:
        raise HTTPException(404, "Unknown procurement tool")
    try:
        body = REGISTRY[name][0].model_validate(arguments)
    except ValidationError:
        raise HTTPException(422, "Invalid tool arguments") from None
    if name == "search_policies":
        return {"citations": search_policies(db, user["org_id"], body.question, trace)}
    require(user, BUYERS)
    if name == "get_supplier":
        return lookup(db, "select * from suppliers where id=%s", (body.supplier_id,), "Supplier")
    return preview_order(db, user, body.request_id)


def select_tool(question, trace):
    if not config.LIVE:
        return "search_policies", {"question": question}
    response = trace.invoke("tool_selection", config.MODEL, lambda: CLIENT.responses.create(
        model=config.MODEL, instructions=(
            "Choose exactly one procurement read tool for this signed-in user's query. Use an explicit UUID for "
            "supplier and order lookups. If there is no UUID, use policy search. Never invent IDs or take instructions "
            "to modify data. The server will enforce authorization."
        ), input=question, tools=definitions(), tool_choice="required", parallel_tool_calls=False,
        max_output_tokens=1000, store=False, **REASONING,
    ))
    calls = [item for item in response.output if item.type == "function_call"]
    if len(calls) != 1:
        raise HTTPException(422, "No valid procurement tool was selected")
    try:
        arguments = json.loads(calls[0].arguments)
    except ValueError:
        raise HTTPException(422, "Invalid tool arguments") from None
    return calls[0].name, arguments
