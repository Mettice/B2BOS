import pytest
from pydantic import ValidationError

from app.schemas.llm_extraction import ExtractedFact
from app.services.fact_extractor import quote_is_in


BUDGET = {
    "field": "budget",
    "product": None,
    "value": "900 to 1,000 USD",
    "amount": 900,
    "amount_max": 1000,
    "unit": None,
    "currency": "USD",
    "quote": "Our budget is 900 to 1,000 USD"
}


def test_a_budget_range_keeps_both_numbers():
    fact = ExtractedFact(**BUDGET)

    assert (fact.amount, fact.amount_max) == (900, 1000)


def test_an_unknown_field_is_rejected():
    with pytest.raises(ValidationError):
        ExtractedFact(**{**BUDGET, "field": "customer_mood"})


def test_a_fact_without_a_quote_is_rejected():
    without_quote = {k: v for k, v in BUDGET.items() if k != "quote"}

    with pytest.raises(ValidationError):
        ExtractedFact(**without_quote)


def test_a_quote_over_several_lines_is_found():
    assert quote_is_in("Soap 1L\n 8 per case", "Offer:\nSoap 1L\n\n8 per case")


@pytest.mark.parametrize("quote", ["USD 4.10", "", "   "])
def test_a_quote_that_is_not_in_the_email_is_refused(quote):
    assert not quote_is_in(quote, "We can offer USD 4.20")


@pytest.mark.parametrize("quote, body", [
    ("jusqu'à 5 palettes", "Nous prenons jusqu\u2019à 5 palettes."),
    ("Quantity : 5 pallets", "Quantity: 5 pallets"),
    ("5-10 pallets", "We need 5\u201310 pallets"),
    ("€ 4.20", "Price per case € 4.20"),
])
def test_typing_variants_still_match(quote, body):
    assert quote_is_in(quote, body)


def test_part_of_a_number_does_not_match():
    assert not quote_is_in("10 units", "We need 110 units")
    assert not quote_is_in("USD 4", "We can offer USD 45")
    assert not quote_is_in("USD 4", "We can offer USD 4.20")
    assert not quote_is_in("200 USD", "We can offer 1,200 USD")
