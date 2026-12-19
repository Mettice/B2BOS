from sqlalchemy.exc import IntegrityError

from app.db.database import SessionLocal
from app.db.models import EmailClassificationRecord
from app.schemas.classification import EmailClassification


def get_classification(
    email_id: int
) -> EmailClassification | None:

    with SessionLocal() as db:
        record = db.query(
            EmailClassificationRecord
        ).filter_by(email_id=email_id).first()

        if record is None:
            return None

        return EmailClassification(
            category=record.category,
            intent=record.intent,
            priority=record.priority,
            requires_response=record.requires_response,
            summary=record.summary
        )


def save_classification(
    email_id: int,
    classification: EmailClassification,
    model_used: str
) -> bool:

    with SessionLocal() as db:
        existing = db.query(
            EmailClassificationRecord
        ).filter_by(email_id=email_id).first()

        if existing:
            return False

        record = EmailClassificationRecord(
            email_id=email_id,
            category=classification.category.value,
            intent=classification.intent,
            priority=classification.priority.value,
            requires_response=classification.requires_response,
            summary=classification.summary,
            model_used=model_used
        )

        db.add(record)

        try:
            db.commit()

        except IntegrityError:
            db.rollback()

            existing = db.query(
                EmailClassificationRecord
            ).filter_by(email_id=email_id).first()

            if existing:
                return False

            raise

        return True