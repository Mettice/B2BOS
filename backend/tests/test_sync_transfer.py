"""Verify the scheduled sync can skip old bodies without hiding pending work."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db.models import (
    Base, Email, EmailClassificationRecord, ConversationStateRecord,
    ReplyDraftRecord, AttachmentRecord, AttachmentCheck, MailboxSnapshot,
)
from app.repositories import sync_repository, draft_repository, deal_outcome_repository
from app.services import conversation_service as conversations
from app.services import draft_service, follow_up_service, sync_scheduler

NOW = datetime.now(timezone.utc).replace(tzinfo=None)
US, BUYER = "sales@example.test", "buyer@example.test"


def email(mid, tid="t", days=5, outbound=False, folder="in", account="a"):
    return Email(account_id=account, folder_id=folder, thread_id=tid, message_id=mid,
                 sender=US if outbound else BUYER, recipient=BUYER if outbound else US,
                 subject="test", body="body"*10000, message_text="text"*10000,
                 received_at=NOW-timedelta(days=days), facts_extracted_at=NOW)


@pytest.fixture
def local(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    for module in (sync_repository, draft_repository, deal_outcome_repository, draft_service):
        monkeypatch.setattr(module, "SessionLocal", session)
    monkeypatch.setenv("COMPANY_EMAIL_ADDRESSES", US)
    with session() as db:
        db.add(MailboxSnapshot(account_id="a", folders=[dict(id="hidden", type="drafts")]))
        db.add_all([email("first"), email("hidden", folder="hidden", days=0, outbound=True),
                    email("other", account="b", days=0), email("sent", tid="s", outbound=True),
                    email("news", tid="n")])
        db.flush()
        db.add_all([EmailClassificationRecord(email_id=i, category=category, model_used="demo",
                    intent="test", priority="low", requires_response=False, summary="test")
                    for i, category in ((1,"other"),(5,"newsletter"))])
        db.add(AttachmentCheck(email_id=1, attempts=0, done=True))
        db.add(AttachmentRecord(email_id=1, zoho_id="file", name="a.pdf", size=100000,
                                text="file"*25000, from_scan=False, problem="",
                                created_at=NOW-timedelta(minutes=2)))
        db.add(ConversationStateRecord(account_id="a", thread_id="t", last_message_id="first",
                                       state={}, model_used="demo"))
        db.add(ReplyDraftRecord(account_id="a", thread_id="t", answers_message_id="first",
            contact_type="buyer", urgency="normal", urgency_reason="", customer_wants="test",
            missing_information=[], points_to_check=[], draft="reply"*2000, warnings=[],
            model_used="demo", status="waiting", created_at=NOW))
        db.commit()
    yield session, engine
    engine.dispose()


def index():
    return sync_repository.read_sync_index("a", conversations.NOT_BUSINESS)


def test_no_unchanged_bodies_or_files_in_sync(local, monkeypatch):
    _, engine = local
    statements = []
    event.listen(engine, "before_cursor_execute", lambda c, cursor, statement, *a: statements.append(statement))
    monkeypatch.setattr(sync_scheduler, "connected_accounts", lambda: ["a"])
    monkeypatch.setattr(sync_scheduler, "refresh_mailbox_folders", AsyncMock(return_value={}))
    monkeypatch.setattr(sync_scheduler, "ingest_emails", AsyncMock(return_value={}))
    for module in (conversations, draft_service, follow_up_service):
        monkeypatch.setattr(module, "load_conversation", lambda *a: pytest.fail("Loaded a body"))
    result = asyncio.run(sync_scheduler._sync_all_accounts())["a"]
    assert result["threads"] == {"unchanged":1, "not_business":1, "no_customer_message":1}
    assert result["drafts"] == {"unchanged":1}
    assert result["reminders"] == {}
    for sql in statements:
        cols = sql.lower().split("from ")[0]
        for field in ("emails.message_text","emails.body","attachments.text","reply_drafts.draft"):
            assert field not in cols


def test_new_files_or_retry_and_new_message_are_processed(local):
    session, _ = local
    with session() as db:
        check = db.get(AttachmentCheck, 1)
        check.done = False
        db.commit()
        assert "t" not in index().understood and "t" not in index().drafts
        check.done = True
        db.get(AttachmentRecord, 1).created_at = NOW+timedelta(seconds=5)
        db.commit()
        assert "t" not in index().drafts
        db.get(ReplyDraftRecord, 1).status = "sent"
        db.commit()
        assert index().drafts["t"] == "unchanged"
        db.get(Email, 1).facts_extracted_at = None
        db.commit()
        assert "t" not in index().understood
        db.add(email("new", days=0))
        db.commit()
        assert "t" not in index().understood and "t" not in index().drafts


def test_due_reminder_fetches_only_current_body(local, monkeypatch):
    session, _ = local
    with session() as db:
        db.add(email("answer", outbound=True, days=4))
        db.commit()
    snapshot = index()
    full = [dict(item, body="real text") for item in snapshot.headers["t"]]
    submit = AsyncMock(return_value="written")
    monkeypatch.setattr(follow_up_service, "update_follow_up", submit)
    monkeypatch.setattr(follow_up_service, "load_conversation", lambda *a: full)
    assert asyncio.run(follow_up_service.update_all_follow_ups("a", snapshot)) == {"written":1}
    submit.assert_awaited_once_with("a", "t", full)
    full.append(dict(message_id="arrived-during-run"))
    assert asyncio.run(follow_up_service.update_all_follow_ups("a", snapshot)) == {}
    submit.assert_awaited_once()
