"""Turn the facts of a thread into the boxes of the deal note.

Plain code, no Claude: it only groups facts that were already checked
against the emails.
"""
import re


# Box name, the fact fields in it, and whether an empty box is shown.
BOXES = [
    ("Goods", {"product"}, True),
    ("Quantity", {"quantity"}, True),
    ("Price", {"price"}, True),
    ("Budget", {"budget"}, False),
    ("Minimum order", {"minimum_order"}, False),
    ("Delivery terms", {"incoterm"}, True),
    ("Destination", {"destination"}, True),
    ("Payment", {"payment_terms"}, True),
    ("Timing", {"delivery_date"}, True),
    ("Packing", {"units_per_case", "cases_per_pallet"}, False)
]

INCOTERM = re.compile(
    r"\b(EXW|FCA|FAS|FOB|CFR|CIF|CPT|CIP|DAP|DPU|DDP)\b", re.IGNORECASE
)
MAX_VALUES = 3


def _describe(fact: dict, name_product: bool) -> str:
    if name_product and fact["product"] and fact["field"] != "product":
        return f"{fact['product']}: {fact['value']}"

    return fact["value"]


def _latest_values(facts: list[dict], name_product: bool) -> dict | None:
    """The values from the newest email that mentions this box."""
    if not facts:
        return None

    newest = facts[-1]["email_id"]
    values = list(dict.fromkeys(
        _describe(fact, name_product)
        for fact in facts if fact["email_id"] == newest
    ))

    return {
        "values": values[:MAX_VALUES],
        "more": max(0, len(values) - MAX_VALUES)
    }


def _goods(facts: list[dict]) -> list[dict]:
    """Every product mentioned, also those that only have a price."""
    goods = []

    for fact in facts:
        name = (
            fact["value"] if fact["field"] == "product" else fact["product"]
        )

        if name:
            goods.append({**fact, "field": "product", "value": name})

    return goods


def _terms_differ(facts: list[dict]) -> bool:
    """True when each side named delivery terms and none is shared."""
    sides = {"customer": set(), "company": set()}

    for fact in facts:
        sides[fact["stated_by"]] |= {
            term.upper() for term in INCOTERM.findall(fact["value"])
        }

    return (
        bool(sides["customer"]) and bool(sides["company"])
        and not sides["customer"] & sides["company"]
    )


def build_deal_note(facts: list[dict]) -> list[dict]:
    note = []

    # With a single product, repeating its name in every box is noise.
    products = {fact["value"].casefold() for fact in _goods(facts)}
    name_product = len(products) > 1

    for name, fields, always in BOXES:
        found = (
            _goods(facts) if name == "Goods"
            else [fact for fact in facts if fact["field"] in fields]
        )

        if not found and not always:
            continue

        note.append({
            "name": name,
            "customer": _latest_values(
                [f for f in found if f["stated_by"] == "customer"],
                name_product
            ),
            "company": _latest_values(
                [f for f in found if f["stated_by"] == "company"],
                name_product
            ),
            "differs": name == "Delivery terms" and _terms_differ(found),
            "sources": [
                {
                    "email_id": fact["email_id"],
                    "attachment_id": fact.get("attachment_id"),
                    "value": _describe(fact, name_product),
                    "stated_by": fact["stated_by"],
                    "received_at": fact["received_at"],
                    "quote": fact["quote"]
                }
                for fact in reversed(found)
            ]
        })

    return note
