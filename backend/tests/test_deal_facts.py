import pytest
from pydantic import ValidationError

from app.schemas.llm_extraction import ExtractedFact


BUDGET = {
    "field": "budget",
    "status": "proposed",
    "product": None,
    "value": "€700–€800, including delivery",
    "amount": 700,
    "amount_max": 800,
    "unit": None,
    "currency": "EUR",
    "message_id": "4",
    "quote": "approximately €700–€800, including delivery"
}


def test_a_budget_range_keeps_both_numbers():
    fact = ExtractedFact(**BUDGET)

    assert (fact.amount, fact.amount_max) == (700, 800)


def test_an_unknown_field_is_rejected():
    with pytest.raises(ValidationError):
        ExtractedFact(**{**BUDGET, "field": "customer_mood"})


def test_a_fact_without_a_quote_is_rejected():
    without_quote = {k: v for k, v in BUDGET.items() if k != "quote"}

    with pytest.raises(ValidationError):
        ExtractedFact(**without_quote)