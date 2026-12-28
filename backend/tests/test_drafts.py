"""Draft tests with invented emails. No Claude call.

Run from backend/:  python -m pytest tests/test_drafts.py
"""
import asyncio

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.repositories import draft_repository
from app.schemas.draft import ReplyDraft
from app.services import draft_service
from app.services.draft_service import find_new_numbers


def message(number, direction, body):
    return {
        "message_id": str(number), "direction": direction,
        "received_at": "2026-01-01", "subject": "Soap", "body": body
    }


ASKED = [message(1, "inbound", "Price for 1,200 boxes of soap?")]


def test_an_invented_price_is_caught():
    assert find_new_numbers("Our price is EUR 4.20 per box.", ASKED) == ["4.20"]


def test_known_numbers_blanks_and_lists_are_fine():
    draft = "1. Soap, 1,200 boxes: [PRICE: soap 500ml]\n2. [CONFIRM: 24h stock]"

    assert find_new_numbers(draft, ASKED) == []


@pytest.fixture
def thread(monkeypatch):
    """A thread in memory and a fake Claude that counts its calls."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(
        draft_repository, "SessionLocal", sessionmaker(bind=engine)
    )
    monkeypatch.setattr(draft_service, "get_unchecked_emails", lambda *_: [])
    monkeypatch.setattr(draft_service, "check_catalog", lambda *_: None)
    state = {"messages": list(ASKED), "calls": 0}

    async def fake_claude(conversation, catalog):
        state["calls"] += 1
        return ReplyDraft(
            contact_type="buyer", urgency="normal", urgency_reason="",
            customer_wants="Soap", missing_information=[],
            points_to_check=[], draft="We can offer EUR 9.99."
        )

    monkeypatch.setattr(draft_service, "write_draft", fake_claude)
    monkeypatch.setattr(
        draft_service, "load_conversation", lambda *_: state["messages"]
    )

    return state


def update():
    return asyncio.run(draft_service.update_draft("a", "t"))


def test_a_message_is_answered_once_and_the_price_is_flagged(thread):
    assert [update(), update()] == ["written", "unchanged"]
    assert thread["calls"] == 1

    draft = draft_repository.get_latest_draft("a", "t")
    assert draft.status == "waiting"
    assert draft.warnings == ["The number 9.99 is not in the conversation"]


def test_a_new_message_replaces_the_waiting_draft(thread):
    update()
    thread["messages"].append(message(2, "inbound", "Also shampoo please"))

    assert update() == "written"
    assert draft_repository.get_latest_draft("a", "t").answers_message_id == "2"


def test_a_waiting_draft_goes_away_once_the_company_answers(thread):
    update()
    thread["messages"].append(message(2, "outbound", "Here is our offer"))

    assert update() == "no_reply_needed"
    assert draft_repository.get_latest_draft("a", "t") is None


def test_the_schema_keeps_enums_free_of_extra_keys():
    """Claude gets an enum as a plain reference, as in the facts schema."""
    fields = ReplyDraft.model_json_schema()["properties"]

    assert list(fields["contact_type"]) == ["$ref"]
    assert list(fields["urgency"]) == ["$ref"]
