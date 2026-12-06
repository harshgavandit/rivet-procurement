import json
import re
from decimal import Decimal, InvalidOperation
from time import perf_counter
from typing import Literal
from unicodedata import category

from pydantic import ValidationError

from backend import config
from backend.ai.client import Trace
from backend.ai.evidence import EXTRACTION_RULES, INSTRUCTION, EvidenceModel, sanitized
from backend.domain.models import QuoteData, price


QUOTE_EVIDENCE_VERSION = 2
QUOTE_LAYOUT = """A quote can contain a headerless pipe-delimited item row in this order:
SKU | item name | quantity | unit price
Treat each such row as an item even when it has no Markdown table header or surrounding pipes.
The fourth column is the unit price, including when currency is stated on a separate line.
For an item in a table, use the full original row as its evidence. Also read labeled tables and prose offers."""


class EvidenceLine(EvidenceModel):
    sku: str
    name: str
    quantity: int
    unit_price: str
    evidence: str


class Term(EvidenceModel):
    key: Literal["currency", "tax_pct", "shipping", "delivery_days", "payment_days"]
    value: str
    evidence: str


class ExtractedQuote(EvidenceModel):
    items: list[EvidenceLine]
    terms: list[Term]
    conditions: list[str]


class ContractFacts(EvidenceModel):
    terms: list[Term]
    conditions: list[str]


TERM_PATTERNS = {
    "currency": r"currency\s*:\s*(USD)",
    "tax_pct": r"tax\s*:\s*(\d+(?:\.\d{1,2})?)\s*%",
    "shipping": r"shipping\s*:\s*\$?(\d+(?:\.\d{1,2})?)",
    "delivery_days": r"delivery\s*:\s*(\d+)\s*days?",
    "payment_days": r"payment\s*:\s*(?:net\s+)?(\d+)\s*days?",
}
ITEM = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9._-]{0,39})\s*\|\s*([^|\n]{1,160}?)\s*"
    r"\|\s*(\d{1,7})\s*\|\s*\$?(\d+(?:\.\d{1,2})?)\s*$", re.M,
)
TERM_LABELS = {
    "currency": r"currency|denomination|priced in|quoted in|prices in", "tax_pct": r"tax|VAT|GST", "shipping": r"shipping|freight",
    "delivery_days": r"delivery|lead time|dispatch", "payment_days": r"payment|net",
}
NUMBER_IN_SOURCE = re.compile(r"(?<![\w.])[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\w|\.\d)")
NUMERIC_VALUE = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
USD_AMOUNT = rf"(?:USD[ \t]*|\$[ \t]*)?{NUMERIC_VALUE}(?:[ \t]*USD)?"
QUOTED_TOTAL = re.compile(
    rf"(?:grand total|quotation total|landed total|total payable|total due)[ \t]*[:=]?[ \t]*{USD_AMOUNT}\s*\.?", re.I,
)
LINE_TOTAL = re.compile(rf"line total[ \t]*[:=][ \t]*{USD_AMOUNT}\s*\.?", re.I)
PROSE_ITEM = re.compile(
    r"(?:we offer\s+)?(?P<quantity>\d{1,7})\s+(?:units?|pieces?|pcs)\s+of\s+"
    r"(?P<name>[^()|\n]{1,160}?)\s+\(SKU\s+(?P<sku>[A-Za-z0-9][A-Za-z0-9._-]{0,39})\)\s+"
    rf"for\s+(?:USD\s*|\$\s*)?{NUMERIC_VALUE}(?:\s+USD)?\s+(?:per\s+(?:unit|piece)|each)\.?", re.I,
)
PROSE_TERMS = {
    "currency": r"(?:offer\s+)?denomination\s*:\s*(USD)",
    "tax_pct": rf"(?:quoted\s+)?(?:sales\s+tax|tax|VAT|GST)\s+(?:is\s+|rate\s+is\s+)?{NUMERIC_VALUE}\s*(?:%|percent)",
    "shipping": rf"(?:shipping|freight)(?:\s+charge)?\s+is\s+{USD_AMOUNT}",
    "delivery_days": r"(?:lead time|delivery time)\s+is\s+(\d+)\s+(?:calendar\s+)?days?(?: from receipt of (?:the )?order)?",
    "payment_days": r"(?:terms of payment are|payment terms are)\s+Net\s+(\d+)\s+(?:calendar\s+)?days?",
}
COMMERCIAL_LANGUAGE = re.compile(
    r"\b(?:price|pricing|cost|tax|VAT|GST|freight|shipping|delivery|lead time|payment|net|payable|total|"
    r"discount|surcharge|rate|per (?:unit|piece)|each|USD|INR|EUR|GBP|dollars?|rupees?|euros?)\b", re.I,
)
# Decimal or comma-grouped figures read as money wherever they appear. Plain integers
# (dates, references, phone numbers, warranty months) only count beside commercial wording.
MONEY_FIGURE = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d*\.\d+)(?!\d|\.\d)")
VALUE_CHANGE = re.compile(
    r"\b(?:free|waiv(?:e|ed|er)|discount(?:ed)?|surcharge|rebate|instead of|revised|corrected|actual (?:price|cost|total))\b", re.I,
)
CONTACT_LABEL = re.compile(r"\b(?:shipping|delivery|billing|payment)\s+(?:address|contact|phone)\b", re.I)
TABLE_HEADERS = {
    "sku": "sku", "item code": "sku", "part number": "sku",
    "item": "name", "product": "name", "description": "name", "product name": "name", "item name": "name",
    "qty": "quantity", "quantity": "quantity", "unit price": "unit_price", "price per unit": "unit_price",
    "line total": "line_total", "extended price": "line_total",
}


def table_labels(cells):
    return [TABLE_HEADERS.get(re.sub(r"\s*\(USD\)$", "", cell, flags=re.I).lower()) for cell in cells]


def literal_match(value, source):
    return bool(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", source, re.I))


def numeric_match(value, source):
    try:
        expected = Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return False
    return expected.is_finite() and any(
        Decimal(match.replace(",", "")) == expected for match in NUMBER_IN_SOURCE.findall(source)
    )


def normalize_value(key, value):
    value = value.strip()
    if key == "currency":
        return "USD" if value.upper() == "USD" else None
    if key in {"delivery_days", "payment_days"}:
        found = re.fullmatch(r"(?:net\s+)?(\d+)(?:\s+(?:calendar\s+)?days?)?", value, re.I)
    elif key == "tax_pct":
        found = re.fullmatch(NUMERIC_VALUE + r"(?:\s*(?:%|percent))?", value, re.I)
    else:
        found = re.fullmatch(r"(?:USD\s*|\$\s*)?" + NUMERIC_VALUE + r"(?:\s*USD)?", value, re.I)
    return found[1].replace(",", "") if found else None


def quote_rows(text):
    lines = []
    columns = None
    headings = []
    malformed = False
    for raw in text.splitlines():
        row = raw.strip()
        if "|" not in row:
            columns = None
            continue
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        labels = table_labels(cells)
        if {"sku", "name", "quantity", "unit_price"}.issubset(labels):
            recognized = [label for label in labels if label]
            malformed |= len(recognized) != len(set(recognized))
            columns, headings = labels, cells
            continue
        if columns is not None:
            if all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells):
                continue
            values = dict(zip(columns, cells))
            sku = values.get("sku", "")
            name = values.get("name", "")
            quantity = values.get("quantity", "")
            price = normalize_value("unit_price", values.get("unit_price", ""))
            if (len(cells) != len(columns) or not sku or not name or len(quantity) > 7
                    or not quantity.isascii() or not quantity.isdigit() or price is None):
                malformed = True
                continue
            if any(label is None and cell and unclassified_claim(f"{heading}: {cell}")
                   for label, heading, cell in zip(columns, headings, cells, strict=True)):
                malformed = True
                continue
            if "line_total" in values:
                line_total = normalize_value("unit_price", values["line_total"])
                if line_total is None or Decimal(line_total) != int(quantity) * Decimal(price):
                    malformed = True
                    continue
            lines.append(EvidenceLine(sku=sku, name=name, quantity=int(quantity), unit_price=price, evidence=row))
        elif match := ITEM.fullmatch(row):
            lines.append(EvidenceLine(sku=match[1], name=match[2], quantity=int(match[3]), unit_price=match[4], evidence=row))
    return lines, malformed


def literal_quote(text):
    matches = {}
    for key, pattern in TERM_PATTERNS.items():
        matches[key] = list(re.finditer(rf"^{pattern}\s*$", text, re.I | re.M))
    terms = [
        Term(key=key, value=found[0].group(1).upper(), evidence=found[0].group(0).strip())
        for key, found in matches.items() if len(found) == 1
    ]
    lines, malformed = quote_rows(text)
    conditions = [m.strip() for m in re.findall(r"^Condition:\s*(.+)$", text, re.M | re.I)]
    ambiguous = malformed or any(len(found) > 1 for found in matches.values())
    return ExtractedQuote(items=lines, terms=terms, conditions=conditions), ambiguous


def unclassified_claim(fragment, *, include_labels=True):
    """Whether text outside the recognized layout could compete with a commercial value."""
    if (any(category(char) == "Sc" for char in fragment) or MONEY_FIGURE.search(fragment)
            or VALUE_CHANGE.search(fragment)):
        return True
    return bool(NUMBER_IN_SOURCE.search(fragment)) and (
        not include_labels or bool(COMMERCIAL_LANGUAGE.search(CONTACT_LABEL.sub("", fragment)))
    )


def quote_fragments(line):
    # Sentence boundaries do not split decimals, SKUs or table cells.
    return [part.strip() for part in re.split(r"(?<=\.)[ \t]+", line) if part.strip()]


def independent_quote(clean_pages, original_pages, *, allow_prose):
    """Read supported source layouts and account for competing claims across the document."""
    text = "\n".join(clean_pages)
    items, malformed = quote_rows(text)
    table_rows = {item.evidence for item in items}
    projected = []
    terms = []
    grand_totals, line_totals = [], []
    unsupported = False
    conditions = []
    for original, clean in zip(original_pages, clean_pages, strict=True):
        accepted = []
        projected.append(accepted)
        for raw in original.splitlines():
            if INSTRUCTION.search(raw) and unclassified_claim(raw, include_labels=False):
                unsupported = True
        for raw in clean.splitlines():
            line = raw.strip()
            if line.casefold().startswith("condition:"):
                condition = line[10:].strip()
                if unclassified_claim(condition):
                    unsupported = True
                elif condition:
                    conditions.append(condition)
                continue
            if "|" in line:
                cells = [cell.strip() for cell in line.strip("|").split("|")]
                if (line in table_rows or {"sku", "name", "quantity", "unit_price"}.issubset(table_labels(cells))
                        or all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells)):
                    accepted.append(line)
                elif unclassified_claim(line):
                    unsupported = True
                continue
            for fragment in quote_fragments(line):
                if match := QUOTED_TOTAL.fullmatch(fragment):
                    grand_totals.append(match[1])
                    continue
                if match := LINE_TOTAL.fullmatch(fragment):
                    line_totals.append(match[1])
                    continue
                if allow_prose and (match := PROSE_ITEM.fullmatch(fragment)):
                    items.append(EvidenceLine(sku=match["sku"], name=match["name"], quantity=int(match["quantity"]),
                                              unit_price=match[4], evidence=fragment))
                    accepted.append(fragment)
                    continue
                for key, pattern in TERM_PATTERNS.items():
                    alternatives = (pattern, PROSE_TERMS[key]) if allow_prose else (pattern,)
                    match = next((found for expression in alternatives
                                  if (found := re.fullmatch(expression + r"\.?", fragment, re.I))), None)
                    if match:
                        terms.append(Term(key=key, value=match[1].upper(), evidence=fragment))
                        accepted.append(fragment)
                        break
                else:
                    if unclassified_claim(fragment):
                        unsupported = True
    if (malformed or len({line.sku.casefold() for line in items}) != len(items)
            or len({term.key for term in terms}) != len(terms)):
        return None, [], [], [], "Conflicting commercial terms require human correction."
    if unsupported:
        return None, [], [], [], "The source contains an unverified commercial claim. Confirm pricing and terms before ranking."
    return ExtractedQuote(items=items, terms=terms, conditions=conditions), [
        "\n".join(parts) for parts in projected if parts
    ], grand_totals, line_totals, None


def proven_term(term, text):
    value = normalize_value(term.key, term.value)
    if value is None:
        return False
    evidence = term.evidence
    if not (3 <= len(evidence) <= 600 and evidence in text and re.search(TERM_LABELS[term.key], evidence, re.I)):
        return False
    if term.key == "currency":
        return bool(re.search(r"(?:currency|denomination|priced in|quoted in|prices in)\s*[:=]?\s*(?:is\s+)?USD\b", evidence, re.I))
    # Match the number to the commercial label or unit, rather than accepting
    # any occurrence of that number in a sentence containing the label.
    patterns = {
        "tax_pct": rf"(?:sales tax|tax|VAT|GST)\b[ \t]*(?:(?:is|rate|of|at)\b[ \t]*){{0,2}}[:=]?[ \t]*{NUMERIC_VALUE}\s*(?:%|percent\b)",
        "shipping": rf"(?:shipping|freight)(?:\s+(?:charge|cost|fee))?\s*(?:is|of|at|:|=)?\s*(?:USD\s*|\$\s*)?{NUMERIC_VALUE}(?![\w.,]\d)",
        "delivery_days": r"(?:delivery|lead time|dispatch)\b\s*(?:time\s+)?(?:(?:is|in|of|within)\s+|:\s*){0,2}(\d+)\s*(?:calendar\s+)?days?\b",
        "payment_days": r"(?:\bnet\s+|\bpayment(?:\s+terms?)?\b\s*(?:is|are|:|=)?\s*)(\d+)\s*(?:calendar\s+)?days?\b",
    }
    matches = re.findall(patterns[term.key], evidence, re.I)
    return bool(matches) and all(numeric_match(value, match) for match in matches)


def proven_line(line, text, rows=None):
    evidence = line.evidence
    if len(evidence) > 600 or evidence not in text or not line.sku or not line.name:
        return False
    if not literal_match(line.sku, evidence) or not literal_match(line.name, evidence):
        return False
    price = normalize_value("unit_price", line.unit_price)
    if price is None:
        return False
    if "|" in evidence:
        return any(row.evidence == evidence and row.sku.casefold() == line.sku.casefold()
                   and row.name.casefold() == line.name.casefold() and row.quantity == line.quantity
                   and numeric_match(price, row.unit_price) for row in (rows if rows is not None else quote_rows(text)[0]))
    prose = re.sub(re.escape(line.sku), " ", evidence, flags=re.I)
    prose = re.sub(re.escape(line.name), " ", prose, flags=re.I)
    quantities = re.findall(r"\b(?:qty|quantity)\s*[:=]?\s*(\d+)\b|(?<![\w.,])(\d+)\s+(?:units?|pieces?|pcs)\b", prose, re.I)
    unit_prices = re.findall(
        rf"\b(?:unit price|price per unit)\s*[:=]?\s*(?:USD\s*|\$\s*)?{NUMERIC_VALUE}(?![\w.,]\d)"
        rf"|(?:USD\s*|\$\s*)?{NUMERIC_VALUE}\s*(?:USD\s*)?(?:per\s+(?:unit|piece)|each|/\s*(?:unit|ea))\b",
        prose, re.I,
    )
    return (bool(quantities) and bool(unit_prices)
            and all(int(left or right) == line.quantity for left, right in quantities)
            and all(numeric_match(price, left or right) for left, right in unit_prices))


def same_value(key, left, right):
    if left is None or right is None:
        return False
    if key == "currency":
        return left == right
    return Decimal(left) == Decimal(right)


def reader_disagreements(literal: ExtractedQuote, model: ExtractedQuote):
    """List commercial fields where the model reading differs from the literal parse."""
    disputed = set()
    literal_terms = {term.key: normalize_value(term.key, term.value) for term in literal.terms}
    observed_terms = set()
    for term in model.terms:
        value = normalize_value(term.key, term.value)
        if term.key not in literal_terms or term.key in observed_terms or not same_value(term.key, value, literal_terms[term.key]):
            disputed.add(term.key.replace("_", " "))
        observed_terms.add(term.key)
    disputed.update(key.replace("_", " ") for key in literal_terms.keys() - observed_terms)

    literal_lines = {line.sku.strip().upper(): line for line in literal.items}
    observed_skus = set()
    for line in model.items:
        sku = line.sku.strip().upper()
        reference = literal_lines.get(sku)
        if (reference is None or sku in observed_skus or line.quantity != reference.quantity or not same_value(
            "unit_price", normalize_value("unit_price", line.unit_price), normalize_value("unit_price", reference.unit_price),
        )):
            disputed.add(f"SKU {sku}")
        observed_skus.add(sku)
    disputed.update(f"SKU {sku}" for sku in literal_lines.keys() - observed_skus)
    return sorted(disputed)


def extract_quote(pages, trace: Trace):
    started = perf_counter()
    clean, injection = sanitized(pages)
    text = "\n".join(clean)
    candidate, evidence_pages, totals, line_totals, error = independent_quote(clean, pages, allow_prose=config.LIVE)
    alerts = ["Instruction-like text removed from model input."] if injection else []
    if not config.LIVE:
        trace.record("quote_extraction", "demo-literal-v2", started)
    if error:
        return None, [*alerts, error]
    proven = [term for term in candidate.terms if proven_term(term, text)]
    terms = {term.key: normalize_value(term.key, term.value) for term in proven}
    if not candidate.items or len(terms) != len(TERM_PATTERNS):
        return None, [*alerts, "Missing, conflicting or unsupported commercial terms. Review the source."]
    normalized_lines = []
    for line in candidate.items:
        unit_price = normalize_value("unit_price", line.unit_price)
        if not proven_line(line, text, candidate.items):
            return None, [*alerts, "A quoted item could not be tied to its source."]
        normalized_lines.append({**line.model_dump(exclude={"evidence"}), "unit_price": unit_price})
    try:
        for key in ("delivery_days", "payment_days"):
            terms[key] = int(terms[key])
        data = QuoteData.model_validate({
            **terms, "items": normalized_lines,
            "conditions": [value for value in candidate.conditions if value in text and not INSTRUCTION.search(value)],
        })
    except (ValidationError, ValueError):
        return None, [*alerts, "The extracted quotation did not pass the pricing schema."]
    pricing = price(data)
    if any(Decimal(total.replace(",", "")) != Decimal(pricing["total"]) for total in totals):
        return None, [*alerts, "The quoted grand total differs from the calculated total. Confirm the charges."]
    if line_totals and (len(data.items) != 1 or any(
        Decimal(total.replace(",", "")) != Decimal(pricing["subtotal"]) for total in line_totals
    )):
        return None, [*alerts, "The stated line total could not be reconciled with the verified unit price."]
    if config.LIVE:
        extracted = trace.structured(
            "quote_extraction",
            EXTRACTION_RULES + "\n" + QUOTE_LAYOUT + "\n"
            "Read all USD quotation lines and terms shown, including supported prose rows. For each table item, "
            "copy the entire product name from its description column. Use plain USD for currency, plain numbers "
            "without units or commas for numeric values, and integer day counts. Evidence for each item must show its SKU, "
            "quantity and the explicit price per unit. Evidence for each term must include its label. "
            "Report each observed SKU and each commercial term once. Leave conditions empty.",
            json.dumps({"pages": evidence_pages}), ExtractedQuote,
        )
        if disputed := reader_disagreements(candidate, extracted):
            return None, [*alerts, "The AI reader and the literal parser disagree on "
                          f"{', '.join(disputed)}. Confirm the values against the source."]
    return data, alerts


def extract_contract(pages, trace):
    clean, flagged = sanitized(pages)
    text = "\n".join(clean)
    if config.LIVE:
        model = trace.structured("contract_extraction", EXTRACTION_RULES + " Extract commercial terms and verbatim contract conditions. "
                                 "Use plain numbers without units or commas for numeric values.",
                                 json.dumps({"pages": clean}), ContractFacts)
    else:
        quote, _ = literal_quote(text)
        model = ContractFacts(terms=quote.terms, conditions=quote.conditions)
        trace.record("contract_extraction", "demo-literal-v1", perf_counter())
    return {
        "terms": [{**term.model_dump(), "value": normalize_value(term.key, term.value)}
                  for term in model.terms if proven_term(term, text)],
        "conditions": [value for value in model.conditions if 0 < len(value) <= 2000 and value in text][:15],
        "instruction_flag": flagged,
    }
