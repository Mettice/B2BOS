"""Approval page tests with an invented draft. No Claude or Zoho call.

Run from backend/:  python -m pytest tests/test_inbox.py
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import inbox
from app.db.models import Base, ReplyDraftRecord
from app.repositories import draft_repository


def make_draft(number, contact_type="buyer", urgency="normal"):
    return ReplyDraftRecord(
        id=number, account_id="a", thread_id=str(number),
        answers_message_id="m", contact_type=contact_type, urgency=urgency,
        urgency_reason="", customer_wants="Soap", missing_information=[],
        points_to_check=[], draft="Hello [PRICE: soap]", warnings=[],
        model_used="m"
    )


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://", poolclass=StaticPool,
        connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(draft_repository, "SessionLocal", factory)
    monkeypatch.setattr(inbox, "LOCAL_HOSTS", {"localhost", "testclient"})
    monkeypatch.setattr(inbox, "load_conversation", lambda *_: [{
        "sender": "b@example.com", "subject": "s", "direction": "inbound",
        "received_at": "2026-01-01 10:00:00", "body": "Price?"
    }])

    with factory() as db:
        db.add_all([
            make_draft(1, "supplier", "high"),
            make_draft(2),
            make_draft(3, urgency="high")
        ])
        db.commit()

    app = FastAPI()
    app.include_router(inbox.router)

    return TestClient(app, base_url="http://localhost")


def waiting(client):
    return [draft["id"] for draft in client.get("/api/drafts").json()]


def test_urgent_buyers_come_first_and_suppliers_last(client):
    assert waiting(client) == [3, 2, 1]


def test_a_reply_with_a_blank_is_refused(client):
    answer = client.post("/api/drafts/2/sent", json={"text": "Hi [PRICE: soap]"})

    assert answer.status_code == 400
    assert 2 in waiting(client)


def test_a_sent_reply_leaves_the_list_and_only_once(client):
    send = {"text": "Hi, EUR 4.10"}

    assert client.post("/api/drafts/2/sent", json=send).status_code == 200
    assert client.post("/api/drafts/2/sent", json=send).status_code == 409
    assert waiting(client) == [3, 1]


def test_dismissing_needs_a_json_body(client):
    assert client.post("/api/drafts/1/dismiss").status_code == 422
    assert client.post(
        "/api/drafts/1/dismiss", json={"dismiss": True}
    ).status_code == 200


def test_other_addresses_are_refused(client):
    for path in ("/inbox", "/api/drafts"):
        answer = client.get(path, headers={"host": "example.com"})
        assert answer.status_code == 403


def test_the_page_opens(client):
    assert "Your reply" in client.get("/inbox").text
