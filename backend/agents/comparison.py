from datetime import date, timedelta
from decimal import Decimal

from backend.agents.extraction import QUOTE_EVIDENCE_VERSION
from backend.domain.models import QuoteData, Settings, money, price


def score(rows, weights):
    best_cost = min((Decimal(item["pricing"]["total"]) for item in rows), default=Decimal(0))
    fastest = min((item["delivery_days"] for item in rows), default=0)
    for row in rows:
        total = Decimal(row["pricing"]["total"])
        values = {
            "cost": (best_cost + 1) / (total + 1),
            "delivery": Decimal(fastest + 1) / Decimal(row["delivery_days"] + 1),
            "availability": Decimal(str(row["availability_pct"])) / 100,
            "payment": Decimal(min(row["payment_days"], 90)) / 90,
            "performance": (Decimal("0.75") * Decimal(str(row["on_time_pct"])) / 100
                            + Decimal("0.25") * Decimal(str(row["rating"])) / 5),
        }
        row["components"] = {key: float(money(values[key] * weight)) for key, weight in weights.items()}
        row["score"] = float(money(sum(values[key] * weight for key, weight in weights.items())))


def sort_quotes(rows):
    rows.sort(key=lambda row: (row["score"] is None, -(row["score"] or 0),
                               Decimal(row["pricing"]["total"]) if row["pricing"] else Decimal("Infinity"),
                               row["supplier"].casefold(), row["quote_id"]))


def compare(request, quotes, settings):
    weights = Settings.model_validate(settings).weights.model_dump()
    required = {item["sku"]: item["quantity"] for item in request["items"]}
    rows = []
    for quote in quotes:
        row = {"quote_id": str(quote["id"]), "supplier_id": str(quote["supplier_id"]),
               "supplier": quote["supplier"], "revision": quote["revision"], "alerts": quote["alerts"],
               "score": None, "pricing": None, "components": {}, "complete": False, "active": quote["active"]}
        rows.append(row)
        if not quote["data"]:
            continue
        if quote["status"] == "validated" and quote["evidence_version"] < QUOTE_EVIDENCE_VERSION:
            row["alerts"] = [*row["alerts"], "This quotation requires a fresh analysis under the current evidence checks."]
            continue
        data = QuoteData.model_validate(quote["data"])
        offered = {item.sku: item.quantity for item in data.items}
        availability = sum(min(offered.get(sku, 0), quantity) for sku, quantity in required.items()) / sum(required.values())
        row.update(pricing=price(data), delivery_days=data.delivery_days, payment_days=data.payment_days,
                   tax_pct=str(data.tax_pct), complete=required == offered, conditions=data.conditions,
                   availability_pct=round(100 * availability, 2), on_time_pct=float(quote["on_time_pct"]),
                   rating=float(quote["rating"]))
    score([item for item in rows if item["complete"] and item["active"]], weights)
    sort_quotes(rows)
    return {"criteria": weights, "quotes": rows}


def verify(request, matrix, settings, review_date=None):
    rules = Settings.model_validate(settings)
    if review_date is None:
        reviewed = request["submitted_at"] or request["created_at"]
        review_date = reviewed.date()
    deadline = request["delivery_date"]
    if isinstance(deadline, str):
        deadline = date.fromisoformat(deadline)
    valid_count = sum(row["complete"] and row["active"] for row in matrix["quotes"])
    ranked = []
    for row in matrix["quotes"]:
        checks = []
        if valid_count < rules.minimum_quotes:
            checks.append(f"Requires at least {rules.minimum_quotes} complete quotes from active suppliers.")
        if not row["active"]:
            checks.append("Supplier is inactive.")
        if not row["complete"]:
            checks.append("Verified quote lines must match the requested SKUs and quantities exactly.")
        if row["pricing"]:
            if Decimal(row["pricing"]["total"]) > request["budget"]:
                checks.append("Landed total exceeds the approved request budget.")
            if review_date + timedelta(days=row["delivery_days"]) > deadline:
                checks.append("Quoted lead time misses the requested delivery date.")
            if row["payment_days"] < rules.minimum_payment_days:
                checks.append(f"Payment term is shorter than Net {rules.minimum_payment_days}.")
            if Decimal(row["tax_pct"]) > rules.maximum_tax_pct:
                checks.append(f"Tax exceeds the configured {rules.maximum_tax_pct}% ceiling.")
        ranked.append({**row, "eligible": not checks, "checks": checks, "score": None, "components": {}})
    score([row for row in ranked if row["eligible"]], rules.weights.model_dump())
    sort_quotes(ranked)
    winner = next((row for row in ranked if row["eligible"]), None)
    return {"quotes": ranked, "recommended_quote_id": winner["quote_id"] if winner else None,
            "verified_quote_count": valid_count, "minimum_quotes": rules.minimum_quotes,
            "estimated_savings": str(money(max(Decimal(0), request["budget"] - Decimal(winner["pricing"]["total"])))) if winner else None}
