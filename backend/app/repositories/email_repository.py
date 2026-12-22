from sqlalchemy.exc import IntegrityError
from app.db.database import SessionLocal
from app.db.models import Email
from app.schemas.email import IncomingEmail


def get_known_message_ids(
    account_id: str,
    message_ids: list[str]
) -> set[str]:
    """Return which of these message IDs are already saved."""
    if not message_ids:
        return set()

    with SessionLocal() as db:
        rows = db.query(Email.message_id).filter(
            Email.account_id == account_id,
            Email.message_id.in_(message_ids)
        ).all()

    return {row.message_id for row in rows}


def save_email(email: IncomingEmail) -> bool:

    with SessionLocal() as db:

        existing_email = db.query(Email).filter_by(
            account_id=email.account_id,
            message_id=email.message_id
        ).first()

        if existing_email:
            return False

        new_email = Email(
            account_id=email.account_id,
            message_id=email.message_id,
            folder_id=email.folder_id,
            thread_id=email.thread_id,
            sender=email.sender,
            recipient=email.recipient,
            subject=email.subject,
            body=email.body,
            message_text=email.message_text,
            needs_review=email.needs_review,
            received_at=email.received_at
        )

        db.add(new_email)

        try:
            db.commit()
        except IntegrityError:
            db.rollback()

            if db.query(Email).filter_by(
                account_id=email.account_id,
                message_id=email.message_id
            ).first():
                return False

            raise

        return True