"""Keep bulk message data out of dashboard polls and summary queries."""
from datetime import datetime

import pytest
from sqlalchemy import create_engine, event

from app.api import inbox
from app.db.database import Base, SessionLocal
from app.db.models import Email, MailboxSnapshot
from app.repositories import draft_repository
from app.repositories.mailbox_repository import excluded_folders
from app.services import conversation_service as conversations


@pytest.fixture
def local(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = lambda: SessionLocal(bind=engine)
    for module in (conversations, draft_repository):
        monkeypatch.setattr(module, "SessionLocal", factory)
    monkeypatch.setenv("COMPANY_EMAIL_ADDRESSES", "sales@example.test")
    with factory() as db:
        db.add(MailboxSnapshot(account_id="a", folders=[
            {"id": "i", "type": "inbox", "messages": [{"summary": "x"*50000}]},
            {"id": "d", "type": "custom", "provider_type": "drafts"},
            {"id": "s", "type": "sent"},
        ]))
        for n, (account, folder) in enumerate([("a","i"), ("a","s"), ("a","d"), ("b","d")]):
            db.add(Email(account_id=account, folder_id=folder, thread_id="one",
                         message_id=str(n), body="x"*50000, message_text="test",
                         sender="buyer@example.test", recipient="sales@example.test",
                         subject=str(n), received_at=datetime(2026,1,n+1)))
        db.commit()
    yield factory, engine
    engine.dispose()


def test_folder_filters_headers_and_limit(local, monkeypatch):
    factory, engine = local
    with factory() as db:
        assert excluded_folders(db, "a") == {("a","d")}
        assert excluded_folders(db, "b") == set()
    queries = []
    event.listen(engine, "before_cursor_execute", lambda *args: queries.append(args[2]))
    monkeypatch.setattr(conversations, "get_thread_attachments",
                        lambda *_: pytest.fail("summary fetched attachments"))
    headers = conversations.load_thread_headers("a", "one", latest_only=True)
    assert len(headers) == 1 and headers[0]["message_id"] == "1"
    assert "body" not in headers[0]
    assert [r["subject"] for r in draft_repository.list_other_threads()] == ["3", "0"]
    assert len(draft_repository.list_other_threads(limit=1)) == 1
    assert all("emails.body" not in q and "emails.message_text" not in q for q in queries)
    assert all("mailbox_snapshots.folders" not in q.split("FROM")[0] for q in queries)


def test_marker_is_stable_until_commit(local):
    factory, _ = local
    before = inbox.review_version()
    with factory() as db:
        db.get(MailboxSnapshot, "a").problem = "test"
        db.rollback()
        assert before == inbox.review_version()
        db.get(MailboxSnapshot, "a").problem = "test"
        db.commit()
        assert before["revision"] != inbox.review_version()["revision"]
