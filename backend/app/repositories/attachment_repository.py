from datetime import datetime, timezone

from app.db.database import SessionLocal
from app.db.models import AttachmentCheck, AttachmentRecord, Email


MAX_ATTEMPTS = 3


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_unchecked_emails(account_id: str, thread_id: str) -> list[Email]:
    """Emails of a thread whose attachments were not looked at yet."""
    with SessionLocal() as db:
        done = db.query(AttachmentCheck.email_id).filter_by(done=True)

        return db.query(Email).filter(
            Email.account_id == account_id,
            Email.thread_id == thread_id,
            Email.id.not_in(done)
        ).order_by(Email.received_at, Email.id).all()


def save_attachments(email_id: int, files: list[dict]) -> None:
    """Save the files of an email and mark it as checked, in one step."""
    with SessionLocal() as db:
        db.query(AttachmentRecord).filter_by(email_id=email_id).delete()

        for file in files:
            db.add(AttachmentRecord(
                email_id=email_id, created_at=_now(), **file
            ))

        # The facts were taken without these files, so take them again.
        if any(file["text"] for file in files):
            db.query(Email).filter_by(id=email_id).update(
                {"facts_extracted_at": None}
            )

        db.merge(AttachmentCheck(email_id=email_id, attempts=0, done=True))
        db.commit()


def count_failed_attempt(email_id: int) -> bool:
    """True when it is no use trying this email again."""
    with SessionLocal() as db:
        check = db.get(AttachmentCheck, email_id) or AttachmentCheck(
            email_id=email_id, attempts=0, done=False
        )
        check.attempts += 1
        check.done = check.attempts >= MAX_ATTEMPTS
        gave_up = check.done
        db.add(check)
        db.commit()

    return gave_up


def get_thread_attachments(
    account_id: str, thread_id: str
) -> dict[int, list[dict]]:
    """The files of a thread, by email."""
    with SessionLocal() as db:
        rows = db.query(AttachmentRecord).join(
            Email, Email.id == AttachmentRecord.email_id
        ).filter(
            Email.account_id == account_id, Email.thread_id == thread_id
        ).order_by(AttachmentRecord.id).all()

    result: dict[int, list[dict]] = {}

    for row in rows:
        result.setdefault(row.email_id, []).append({
            "id": row.id,
            "name": row.name,
            "size": row.size,
            "text": row.text,
            "from_scan": row.from_scan,
            "problem": row.problem,
            "read_at": str(row.created_at)
        })

    return result


def get_attachment(attachment_id: int) -> dict | None:
    """One file, with what is needed to download it from the mailbox."""
    with SessionLocal() as db:
        row = db.query(AttachmentRecord, Email).join(
            Email, Email.id == AttachmentRecord.email_id
        ).filter(AttachmentRecord.id == attachment_id).first()

    if row is None:
        return None

    file, email = row

    return {
        "name": file.name,
        "text": file.text,
        "zoho_id": file.zoho_id,
        "account_id": email.account_id,
        "folder_id": email.folder_id,
        "message_id": email.message_id
    }
