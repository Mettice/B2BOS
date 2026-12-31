from datetime import datetime, timedelta, timezone

from sqlalchemy import func, tuple_

from app.db.database import SessionLocal
from app.db.models import ConversationStateRecord, Email, ReplyDraftRecord
from app.repositories.mailbox_repository import excluded_folders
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
    model_used: str,
    status: str = "waiting"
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
            status=status,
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

        if draft is None or draft.status in {"waiting", "queued", "send_unknown"}:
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
            ReplyDraftRecord.status.in_(("sent", "dismissed"))
        ).order_by(ReplyDraftRecord.handled_at.desc()).limit(limit).all()


def has_newer_email_from(
    account_id: str, address: str, moment: str
) -> bool:
    """True when this person wrote after the moment, in any thread."""
    with SessionLocal() as db:
        return db.query(Email.id).filter(
            Email.account_id == account_id,
            func.lower(Email.sender) == address.lower(),
            Email.received_at > datetime.fromisoformat(moment)
        ).first() is not None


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


def list_other_threads(limit: int = 200) -> list[dict]:
    """The latest email of every thread that is not business."""
    with SessionLocal() as db:
        excluded = excluded_folders(db, include_sent=True)
        business = db.query(ConversationStateRecord.id).filter(
            ConversationStateRecord.account_id == Email.account_id,
            ConversationStateRecord.thread_id == Email.thread_id,
        ).exists()
        # Exclude provider folders before ranking so a newer sent message
        # cannot hide an older inbox message in the same thread.
        eligible = db.query(
            Email.id, Email.account_id, Email.thread_id, Email.sender,
            Email.recipient, Email.subject, Email.received_at,
            func.row_number().over(
                partition_by=(Email.account_id, Email.thread_id),
                order_by=(Email.received_at.desc(), Email.id.desc()),
            ).label("position"),
        ).filter(~business)
        if excluded:
            eligible = eligible.filter(
                tuple_(Email.account_id, Email.folder_id).not_in(list(excluded))
            )
        ranked = eligible.subquery()
        rows = db.query(ranked).filter(ranked.c.position == 1).order_by(
            ranked.c.received_at.desc(), ranked.c.id.desc()
        ).limit(limit)
        return [
            {"account_id": row.account_id, "thread_id": row.thread_id,
             "sender": row.sender, "recipient": row.recipient,
             "subject": row.subject, "last_at": str(row.received_at)}
            for row in rows
        ]


def count_work() -> dict:
    """The numbers on the cards, with how many are from the last 7 days."""
    week_ago = (
        datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=7)
    )

    with SessionLocal() as db:
        first_emails = db.query(func.min(Email.received_at).label("first")).join(
            ConversationStateRecord,
            (ConversationStateRecord.account_id == Email.account_id)
            & (ConversationStateRecord.thread_id == Email.thread_id)
        ).group_by(Email.account_id, Email.thread_id).subquery()
        total, recent = db.query(
            func.count(), func.count().filter(first_emails.c.first >= week_ago)
        ).select_from(first_emails).one()

        return {
            "emails": db.query(Email).count(),
            "emails_this_week": db.query(Email).filter(
                Email.received_at >= week_ago
            ).count(),
            "conversations": total,
            "conversations_this_week": recent,
            "sent": db.query(ReplyDraftRecord).filter_by(
                status="sent"
            ).count()
        }
