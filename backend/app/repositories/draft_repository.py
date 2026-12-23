from datetime import datetime, timezone

from app.db.database import SessionLocal
from app.db.models import ReplyDraftRecord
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
