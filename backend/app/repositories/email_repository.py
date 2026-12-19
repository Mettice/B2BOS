from sqlalchemy.exc import IntegrityError
from app.db.database import SessionLocal
from app.db.models import Email
from app.schemas.email import WivaEmail


def save_email(email: WivaEmail) -> bool:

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
            subject=email.subject,
            body=email.body,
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