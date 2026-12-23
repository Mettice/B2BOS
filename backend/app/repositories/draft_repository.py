from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from app.db.database import SessionLocal
from app.db.models import ConversationStateRecord, Email, ReplyDraftRecord
from app.schemas.draft import ReplyDraft


def get_latest_draft(
    account_id: str,
    thread_id: str
) -> ReplyDraftRecord | None:
    with SessionLocal() as db:
        return db.query(ReplyDraftRecord).filter_by(
            account_id=account_id,
            thread_id=thread_id
        ).order_by(ReplyDraftRecord.id.desc()).first()


def save_draft(
    account_id: str,
    thread_id: str,
    answers_message_id: str,
    result: ReplyDraft,
    warnings: list[str],
    model_used: str
) -> None:
    """Save a draft. It replaces a waiting one, which is now out of date."""
    with SessionLocal() as db:
        db.query(ReplyDraftRecord).filter_by(
            account_id=account_id,
            thread_id=thread_id,
            status="waiting"
        ).delete()

        db.add(ReplyDraftRecord(
            account_id=account_id,
            thread_id=thread_id,
            answers_message_id=answers_message_id,
            warnings=warnings,
            model_used=model_used,
            **result.model_dump(mode="json")
        ))
        db.commit()


def discard_waiting_draft(account_id: str, thread_id: str) -> None:
    """Remove a waiting draft, because the company already answered."""
    with SessionLocal() as db:
        db.query(ReplyDraftRecord).filter_by(
            account_id=account_id,
            thread_id=thread_id,
            status="waiting"
        ).delete()
        db.commit()


def list_waiting_drafts() -> list[ReplyDraftRecord]:
    with SessionLocal() as db:
        return db.query(ReplyDraftRecord).filter_by(status="waiting").all()


def get_waiting_draft(draft_id: int) -> ReplyDraftRecord | None:
    with SessionLocal() as db:
        return db.query(ReplyDraftRecord).filter_by(
            id=draft_id, status="waiting"
        ).first()


def finish_draft(
    draft_id: int,
    status: str,
    final_reply: str | None = None
) -> bool:
    """Close a waiting draft. Returns False when it is no longer waiting."""
    with SessionLocal() as db:
        changed = db.query(ReplyDraftRecord).filter_by(
            id=draft_id,
            status="waiting"
        ).update({
            "status": status,
            "final_reply": final_reply,
            "handled_at": datetime.now(timezone.utc).replace(tzinfo=None)
        })
        db.commit()

    return bool(changed)


def reopen_draft(draft_id: int) -> bool:
    """Undo a close, unless a newer draft already took its place."""
    with SessionLocal() as db:
        draft = db.get(ReplyDraftRecord, draft_id)

        if draft is None or draft.status == "waiting":
            return False

        newest = db.query(ReplyDraftRecord.id).filter_by(
            account_id=draft.account_id,
            thread_id=draft.thread_id
        ).order_by(ReplyDraftRecord.id.desc()).first()

        if newest.id != draft_id:
            return False

        draft.status = "waiting"
        draft.final_reply = None
        draft.handled_at = None
        db.commit()

    return True


def list_handled_drafts(limit: int = 100) -> list[ReplyDraftRecord]:
    """Closed drafts, the most recent first."""
    with SessionLocal() as db:
        return db.query(ReplyDraftRecord).filter(
            ReplyDraftRecord.status != "waiting"
        ).order_by(ReplyDraftRecord.handled_at.desc()).limit(limit).all()


def list_business_threads() -> list[tuple[str, str]]:
    """Spam and newsletters never get a conversation state."""
    with SessionLocal() as db:
        return [
            (row.account_id, row.thread_id)
            for row in db.query(
                ConversationStateRecord.account_id,
                ConversationStateRecord.thread_id
            )
        ]


def count_work() -> dict:
    """The numbers on the cards, with how many are from the last 7 days."""
    week_ago = (
        datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=7)
    )

    with SessionLocal() as db:
        first_emails = [
            row.first for row in db.query(
                func.min(Email.received_at).label("first")
            ).join(
                ConversationStateRecord,
                (ConversationStateRecord.account_id == Email.account_id)
                & (ConversationStateRecord.thread_id == Email.thread_id)
            ).group_by(Email.account_id, Email.thread_id)
        ]

        return {
            "emails": db.query(Email).count(),
            "emails_this_week": db.query(Email).filter(
                Email.received_at >= week_ago
            ).count(),
            "conversations": len(first_emails),
            "conversations_this_week": sum(
                first is not None and first >= week_ago
                for first in first_emails
            ),
            "sent": db.query(ReplyDraftRecord).filter_by(
                status="sent"
            ).count()
        }
