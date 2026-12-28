"""Reminder tests with invented emails. No Claude call.

Run from backend/:  python -m pytest tests/test_follow_ups.py
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, ConversationStateRecord, Email
from app.repositories import deal_outcome_repository, draft_repository
from app.schemas.draft import FollowUp
from app.services import draft_service, follow_up_service

NOW = datetime.now(timezone.utc).replace(tzinfo=None)
CUSTOMER, US = "shop@buyer.example", "sales@example.com"


@pytest.fixture
def inbox(monkeypatch):
    """A mailbox in memory and a fake Claude that counts its calls."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)

    for module in (draft_repository, deal_outcome_repository):
        monkeypatch.setattr(module, "SessionLocal", session)

    state = {"calls": 0, "needed": True, "type": "buyer", "session": session}

    def load(account_id, thread_id):
        with session() as db:
            rows = db.query(Email).filter_by(thread_id=thread_id).order_by(
                Email.received_at
            ).all()

        return [
            {
                "message_id": e.message_id, "sender": e.sender,
                "recipient": e.recipient, "subject": "Soap",
                "body": e.message_text, "received_at": str(e.received_at),
                "direction": "outbound" if e.sender == US else "inbound"
            }
            for e in rows
        ]

    async def fake_claude(conversation):
        state["calls"] += 1
        return FollowUp(
            needed=state["needed"], contact_type=state["type"],
            customer_wants="Soap", points_to_check=[],
            draft="Hello, did you see our offer?" if state["needed"] else ""
        )

    monkeypatch.setattr(follow_up_service, "load_conversation", load)
    monkeypatch.setattr(draft_service, "load_conversation", load)
    monkeypatch.setattr(follow_up_service, "write_follow_up", fake_claude)

    with session() as db:
        db.add(ConversationStateRecord(
            account_id="a", thread_id="t", last_message_id="1", state={},
            model_used="m"
        ))
        db.commit()

    return state


def add(inbox, sender, days_ago, thread="t"):
    with inbox["session"]() as db:
        db.add(Email(
            account_id="a", thread_id=thread, folder_id="1", subject="Soap",
            message_id=f"{thread}{sender}{days_ago}", sender=sender,
            recipient=CUSTOMER if sender == US else US, body="b",
            message_text="b",
            received_at=NOW - timedelta(days=days_ago, minutes=5)
        ))
        db.commit()


def run():
    return asyncio.run(follow_up_service.update_all_follow_ups("a"))


def latest():
    return draft_repository.get_latest_draft("a", "t")


def test_nothing_happens_before_day_three(inbox):
    add(inbox, CUSTOMER, 4)
    add(inbox, US, 2)

    assert run() == {}


def test_a_reminder_is_written_once_and_survives_the_next_sync(inbox):
    add(inbox, CUSTOMER, 5)
    add(inbox, US, 3)

    assert run() == {"written": 1}
    asyncio.run(draft_service.update_draft("a", "t"))
    assert run() == {}
    assert inbox["calls"] == 1
    assert latest().status == "waiting"


def test_nobody_is_reminded_while_they_wait_for_us(inbox):
    add(inbox, US, 9)
    add(inbox, CUSTOMER, 8)

    assert run() == {}


def test_the_second_reminder_waits_seven_days_and_is_the_last(inbox):
    add(inbox, CUSTOMER, 29)
    add(inbox, US, 25)
    add(inbox, US, 6)
    assert run() == {}

    with inbox["session"]() as db:
        db.query(Email).filter_by(message_id=f"t{US}6").update(
            {"received_at": NOW - timedelta(days=7, minutes=5)}
        )
        db.commit()

    assert run() == {"written": 1}

    add(inbox, US, 0)
    with inbox["session"]() as db:
        db.query(Email).filter_by(message_id=f"t{US}0").update(
            {"received_at": NOW - timedelta(days=6, hours=30)}
        )
        db.commit()

    assert run() == {}


def test_a_skipped_reminder_comes_back_once_on_day_seven(inbox):
    add(inbox, CUSTOMER, 9)
    add(inbox, US, 8)
    run()
    first = latest().id
    draft_repository.finish_draft(first, "dismissed")

    # Skipped on day 8 already: it stays away.
    assert run() == {}

    with inbox["session"]() as db:
        db.query(draft_repository.ReplyDraftRecord).update(
            {"created_at": NOW - timedelta(days=4)}
        )
        db.commit()

    assert run() == {"written": 1}
    draft_repository.finish_draft(latest().id, "dismissed")
    assert run() == {}


def test_old_silence_is_left_alone(inbox):
    add(inbox, CUSTOMER, 50)
    add(inbox, US, 45)

    assert run() == {}


@pytest.mark.parametrize("needed, kind", [(False, "buyer"), (True, "supplier")])
def test_not_needed_is_remembered_and_never_shown(inbox, needed, kind):
    inbox.update(needed=needed, type=kind)
    add(inbox, CUSTOMER, 5)
    add(inbox, US, 4)

    assert run() == {"not_needed": 1}
    assert run() == {}
    assert draft_repository.list_waiting_drafts() == []
    assert draft_repository.list_handled_drafts() == []


def test_no_reminder_when_they_wrote_in_another_thread(inbox):
    add(inbox, CUSTOMER, 6)
    add(inbox, US, 5)
    assert run() == {"written": 1}

    add(inbox, CUSTOMER.upper(), 1, thread="other")
    run()
    assert latest() is None


def test_a_won_deal_gets_no_reminder(inbox):
    add(inbox, CUSTOMER, 6)
    add(inbox, US, 5)
    deal_outcome_repository.set_outcome("a", "t", "won")

    assert run() == {}
    assert inbox["calls"] == 0


def test_a_new_customer_email_replaces_the_reminder(inbox, monkeypatch):
    add(inbox, CUSTOMER, 6)
    add(inbox, US, 5)
    run()
    add(inbox, CUSTOMER, 0)

    async def reply(conversation, catalog):
        raise ValueError("stop here")

    monkeypatch.setattr(draft_service, "write_draft", reply)
    monkeypatch.setattr(draft_service, "check_catalog", lambda *_: None)
    monkeypatch.setattr(draft_service, "get_unchecked_emails", lambda *_: [])

    # The reply is written because the reminder does not count as one.
    with pytest.raises(ValueError):
        asyncio.run(draft_service.update_draft("a", "t"))
