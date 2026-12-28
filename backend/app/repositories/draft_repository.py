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
    business = set(list_business_threads())
    threads: dict[tuple[str, str], dict] = {}

    with SessionLocal() as db:
        from app.db.models import MailboxSnapshot
        excluded={(a.account_id,f['id']) for a in db.query(MailboxSnapshot).all() for f in a.folders if f.get('provider_type', f['type']) in {'sent','drafts','trash','spam','templates','outbox'}}
        rows = db.query(
            Email.account_id, Email.thread_id, Email.sender,
            Email.recipient, Email.subject, Email.received_at, Email.folder_id
        ).order_by(Email.received_at.desc(), Email.id.desc())

        for row in rows:
            if (row.account_id,row.folder_id) in excluded:
                continue
            key = (row.account_id, row.thread_id)

            if key in business or key in threads:
                continue

            if len(threads) == limit:
                break

            threads[key] = {
                "account_id": row.account_id,
                "thread_id": row.thread_id,
                "sender": row.sender,
                "recipient": row.recipient,
                "subject": row.subject,
                "last_at": str(row.received_at)
            }

    return list(threads.values())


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
