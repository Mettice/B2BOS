"""Where each deal stands, how much was asked for and what it is worth.

Plain code, no Claude. It only uses facts that were checked against the
emails, and leaves a number out when it cannot be sure of it.
"""
import re
from datetime import datetime
from decimal import Decimal

from app.services.price_matcher import PriceMatcher, with_totals


# Euro pallets on the floor of a standard 13.6 m trailer.
PALLETS_PER_TRUCK = 33

PALLET = re.compile(r"\bpal(?:l?ets?|ettes?|etten?)\b|\bplts?\b", re.I)
TRUCK = re.compile(r"\b(?:trucks?|truckloads?|ftl|camions?|lkw)\b", re.I)
CASE = re.compile(r"\b(?:cases?|cartons?|cartouches|kartons?|colis)\b", re.I)
UNIT = re.compile(r"\b(?:units?|pieces?|pcs|bottles?|cans?|jars?)\b", re.I)
TIMES = re.compile(r"(\d+)\s*[x×*]\s*(\d+)")
MONEY = re.compile(
    r"(?:€|\$|£|\b(?:eur|usd|gbp)\b)\s*\d|\d\s*(?:€|\$|£|\b(?:eur|usd|gbp)\b)",
    re.I
)


def _amount(fact: dict) -> float | None:
    """The number of a quantity. "3 x 24 pallets" is 72 pallets."""
    times = TIMES.search(fact["value"])

    if times:
        return float(int(times[1]) * int(times[2]))

    return fact["amount"] if fact["amount"] and fact["amount"] > 0 else None


def _kind(fact: dict) -> str | None:
    text = f"{fact['unit'] or ''} {fact['value']}"

    for kind, pattern in (
        ("pallet", PALLET), ("truck", TRUCK), ("case", CASE), ("unit", UNIT)
    ):
        if pattern.search(text):
            return kind

    return None


def latest_quantities(facts: list[dict]) -> list[dict]:
    """What the customer asked for in the last email with a quantity."""
    asked = [
        fact for fact in facts
        if fact["field"] == "quantity" and fact["stated_by"] == "customer"
    ]

    if not asked:
        return []

    newest = [f for f in asked if f["email_id"] == asked[-1]["email_id"]]
    named = [fact for fact in newest if fact["product"]]

    # A total next to a list of products would count everything twice.
    return named or newest


def count_pallets(quantities: list[dict]) -> int | None:
    """Pallet places, or None when a quantity is not in pallets."""
    total = 0

    for fact in quantities:
        amount, kind = _amount(fact), _kind(fact)

        if amount is None or kind not in ("pallet", "truck"):
            return None

        total += amount * (PALLETS_PER_TRUCK if kind == "truck" else 1)

    return int(total) if 0 < total < 10_000 else None


def list_value(quantities: list[dict], matcher: PriceMatcher) -> dict:
    """The value at list prices, for the products we are sure about."""
    total, products = Decimal(0), 0

    for fact in quantities:
        amount, kind = _amount(fact), _kind(fact)

        if amount is None or kind in (None, "truck") or not fact["product"]:
            continue

        found = matcher.match(fact["product"])

        if not found["sure"]:
            continue

        price = with_totals(found["products"][0])["prices"][kind]

        if price is not None:
            total += Decimal(price) * Decimal(str(amount))
            products += 1

    return {
        "eur": int(total), "products": products, "of": len(quantities)
    }


def find_stage(conversation: list[dict], draft, facts: list[dict]) -> str:
    """new, missing_info, quoted, negotiating or set_aside."""
    latest = conversation[-1]
    price_given = any(
        fact["field"] == "price" and fact["stated_by"] == "company"
        for fact in facts
    )
    our_turn = latest["direction"] == "inbound"

    # Handled here, while the sent email is not in the mailbox yet.
    if our_turn and draft and draft.answers_message_id == latest["message_id"]:
        if draft.status == "dismissed":
            return "set_aside"

        if draft.status == "sent":
            our_turn = False
            price_given = price_given or bool(
                MONEY.search(draft.final_reply or "")
            )

    if our_turn:
        return "negotiating" if price_given else "new"

    return "quoted" if price_given else "missing_info"


def _first(facts: list[dict], field: str) -> str | None:
    """The newest value the customer gave."""
    return next(
        (
            fact["value"] for fact in reversed(facts)
            if fact["field"] == field and fact["stated_by"] == "customer"
        ),
        None
    )


def build_deal(
    conversation: list[dict],
    draft,
    facts: list[dict],
    outcome: str | None,
    matcher: PriceMatcher,
    now: datetime
) -> dict:
    latest = conversation[-1]
    stage = find_stage(conversation, draft, facts)
    quantities = latest_quantities(facts)
    contact_type = draft.contact_type if draft else None
    selling = contact_type != "supplier"
    waiting = (
        draft is not None and draft.status == "waiting"
        and draft.answers_message_id == latest["message_id"]
    )
    moment = latest["received_at"]

    # A skipped reminder does not end the silence, a sent one does.
    if (
        stage in ("quoted", "missing_info") and draft
        and draft.status == "sent" and draft.handled_at
    ):
        moment = max(moment, str(draft.handled_at))

    return {
        "contact": next(
            (
                m["sender"] for m in reversed(conversation)
                if m["direction"] == "inbound"
            ),
            latest["recipient"] or latest["sender"]
        ),
        "subject": latest["subject"],
        "wants": draft.customer_wants if draft else None,
        "contact_type": contact_type,
        "stage": outcome or stage,
        "draft_id": draft.id if waiting else None,
        "last_at": moment,
        "quiet_days": max(0, (now - datetime.fromisoformat(moment)).days),
        "pallets": count_pallets(quantities) if selling else None,
        "quantity": quantities[0]["value"] if quantities else None,
        "more_quantities": max(0, len(quantities) - 1),
        "value": list_value(quantities, matcher) if selling else None,
        "destination": _first(facts, "destination"),
        "timing": _first(facts, "delivery_date"),
        "incoterm": _first(facts, "incoterm")
    }
