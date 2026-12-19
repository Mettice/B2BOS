import logging

from app.db.database import SessionLocal
from app.db.models import Email, EmailClassificationRecord
from app.core.config import settings
from app.services.email_classifier import classify_email
from app.repositories.classification_repository import (
    get_classification,
    save_classification
)

logger = logging.getLogger(__name__)


async def process_unclassified_emails(
    limit: int = 5
) -> dict:

    with SessionLocal() as db:

        emails = (
            db.query(
                Email.id,
                Email.subject,
                Email.body
            )
            .outerjoin(
                EmailClassificationRecord,
                Email.id == EmailClassificationRecord.email_id
            )
            .filter(EmailClassificationRecord.id.is_(None))
            .order_by(Email.id.asc())
            .limit(limit)
            .all()
        )

    summary = {
        "retrieved": len(emails),
        "classified": 0,
        "skipped": 0,
        "failed": 0,
        "requires_response": 0
    }

    for email in emails:

        try:
            existing = get_classification(email.id)

            if existing is not None:
                summary["skipped"] += 1
                continue

            result = await classify_email(
                subject=email.subject,
                body=email.body
            )

            saved = save_classification(
                email_id=email.id,
                classification=result,
                model_used=settings.ANTHROPIC_MODEL
            )

            if saved:
                summary["classified"] += 1

                if result.requires_response:
                    summary["requires_response"] += 1

                logger.info(
                    "Email %s classified as %s",
                    email.id,
                    result.category.value
                )

            else:
                summary["skipped"] += 1

        except Exception:
            summary["failed"] += 1

            logger.exception(
                "Classification failed for email %s",
                email.id
            )

    return summary