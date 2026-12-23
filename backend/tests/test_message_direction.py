import pytest

from app.services.message_direction import check_company_addresses


@pytest.mark.parametrize("value", ["", "the-client-address"])
def test_an_unfinished_address_stops_the_app(monkeypatch, value):
    monkeypatch.setenv("COMPANY_EMAIL_ADDRESSES", value)

    with pytest.raises(RuntimeError):
        check_company_addresses()


def test_real_addresses_are_accepted(monkeypatch):
    monkeypatch.setenv(
        "COMPANY_EMAIL_ADDRESSES", "sales@example.com, info@example.com"
    )

    check_company_addresses()
