"""Deal stages, trucks and values, with invented deals.

Run from backend/:  python -m pytest tests/test_deal_board.py
"""
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.services.deal_board import (
    build_deal,
    count_pallets,
    find_stage,
    latest_quantities,
    list_value
)
from app.services.price_matcher import PriceMatcher


MATCHER = PriceMatcher([
    {"id": 1, "name": "Olive Soap 100g", "units_per_case": 10,
     "cases_per_pallet": 50, "unit_price": 0.5},
    {"id": 2, "name": "Olive Soap 200g", "units_per_case": 10,
     "cases_per_pallet": 50, "unit_price": 0.9}
])


def fact(value, amount=None, unit=None, product=None, field="quantity",
         by="customer", email_id=1):
    return {
        "field": field, "value": value, "amount": amount, "unit": unit,
        "product": product, "stated_by": by, "email_id": email_id
    }


def mail(direction="inbound", number="1"):
    return {
        "direction": direction, "message_id": number, "subject": "Soap",
        "sender": "b@example.com", "recipient": "a@example.com",
        "received_at": "2026-01-01 10:00:00"
    }


def draft(status="waiting", answers="1", final_reply=None):
    return SimpleNamespace(
        id=7, status=status, answers_message_id=answers, handled_at=None,
        final_reply=final_reply, contact_type="buyer", customer_wants="Soap"
    )


PRICE = fact("EUR 1", field="price", by="company")


@pytest.mark.parametrize("direction, saved, facts, stage", [
    ("inbound", draft(), [], "new"),
    ("inbound", None, [], "new"),
    ("inbound", draft(), [PRICE], "negotiating"),
    ("outbound", None, [], "missing_info"),
    ("outbound", None, [PRICE], "quoted"),
    ("inbound", draft("sent", final_reply="EUR 4.20 per case"), [], "quoted"),
    ("inbound", draft("sent", final_reply="How many?"), [], "missing_info"),
    ("inbound", draft("dismissed"), [], "set_aside"),
    # They wrote again after the last reply.
    ("inbound", draft("sent", answers="0"), [PRICE], "negotiating")
])
def test_the_stage_follows_from_the_emails(direction, saved, facts, stage):
    assert find_stage([mail(direction)], saved, facts) == stage


@pytest.mark.parametrize("quantities, pallets", [
    ([fact("72 pallets", 72, "pallets")], 72),
    ([fact("3 x 24 pallets", 24, "pallets")], 72),
    ([fact("2 full trucks", 2, "truck")], 66),
    ([fact("10 palettes", 10, "palettes"), fact("5 plts", 5, "plt")], 15),
    ([fact("500 cases", 500, "cases")], None),
    ([fact("10 pallets", 10, "pallets"), fact("some cases")], None),
    ([fact("a few pallets", None, "pallets")], None),
    ([], None)
])
def test_pallets_are_only_counted_when_they_are_certain(quantities, pallets):
    assert count_pallets(quantities) == pallets


def test_the_newest_quantities_count_and_a_total_is_not_added():
    facts = [
        fact("5 pallets", 5, "pallets", "Soap"),
        fact("9 pallets", 9, "pallets", "Soap", email_id=2),
        fact("9 pallets in total", 9, "pallets", email_id=2),
        fact("33 pallets", 33, "pallets", "Soap", by="company", email_id=3)
    ]

    assert count_pallets(latest_quantities(facts)) == 9


def test_the_value_only_covers_products_that_are_certain():
    quantities = [
        fact("2 pallets", 2, "pallets", "Olive Soap 100g"),
        fact("10 cases", 10, "cases", "Olive Soap 200g"),
        fact("4 pallets", 4, "pallets", "Olive Soap"),
        fact("1 truck", 1, "truck", "Olive Soap 100g")
    ]

    # 2 x 250 + 10 x 9
    assert list_value(quantities, MATCHER) == {
        "eur": 590, "products": 2, "of": 4
    }


def test_a_decision_wins_and_the_quiet_days_are_counted():
    deal = build_deal(
        [mail(), mail("outbound", "2")], None, [PRICE], "won", MATCHER,
        datetime(2026, 1, 8, 12)
    )

    assert deal["stage"] == "won"
    assert deal["quiet_days"] == 7
    assert deal["contact"] == "b@example.com"
    assert deal["draft_id"] is None
