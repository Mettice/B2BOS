"""Sync tests with a fake inbox. No Zoho account or API key needed.

Run from backend/:  python -m pytest tests/test_email_sync.py
"""
import asyncio

import pytest

from app.integrations.zoho import email_service


def make_inbox(count):
    return [{"messageId": i, "subject": f"email {i}"} for i in range(count, 0, -1)]


def run(inbox, saved, batch_size=10, max_emails=500):
    """Newest first, like Zoho. Returns the fetched IDs and the pages asked for."""
    pages = []

    async def fake_fetch(account_id, limit=1, start=1):
        pages.append(start)
        return inbox[start - 1:start - 1 + limit]

    original = email_service.fetch_emails
    email_service.fetch_emails = fake_fetch

    try:
        emails = asyncio.run(email_service.fetch_new_emails(
            "account",
            is_known=lambda ids: {i for i in ids if int(i) in saved},
            batch_size=batch_size,
            max_emails=max_emails
        ))
    finally:
        email_service.fetch_emails = original

    return [email["messageId"] for email in emails], pages


def test_first_sync_fetches_everything():
    ids, pages = run(make_inbox(23), saved=set())

    assert ids == list(range(23, 0, -1))
    assert pages == [1, 11, 21]


def test_nothing_new_costs_one_page():
    ids, pages = run(make_inbox(23), saved=set(range(1, 24)))

    assert ids == []
    assert pages == [1]


def test_only_new_emails_are_fetched():
    ids, pages = run(make_inbox(30), saved=set(range(1, 28)))

    assert ids == [30, 29, 28]
    # The first page had new emails, so one more page is checked to be safe.
    assert pages == [1, 11]


def test_new_emails_across_pages_are_all_fetched():
    ids, pages = run(make_inbox(40), saved=set(range(1, 16)))

    assert ids == list(range(40, 15, -1))
    assert pages == [1, 11, 21, 31]


def test_email_that_failed_last_time_is_retried():
    saved = set(range(1, 21)) - {18}
    ids, _ = run(make_inbox(20), saved=saved)

    assert ids == [18]


def test_first_sync_of_a_large_mailbox_is_capped():
    ids, _ = run(make_inbox(1000), saved=set(), max_emails=25)

    assert len(ids) == 25


def test_bad_limits_are_rejected():
    with pytest.raises(ValueError):
        run(make_inbox(5), saved=set(), batch_size=0)
