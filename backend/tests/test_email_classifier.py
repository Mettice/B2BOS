import asyncio

from app.db.database import SessionLocal
from app.db.models import Email
from app.core.config import settings
from app.services.email_classifier import classify_email
from app.repositories.classification_repository import (
    get_classification,
    save_classification
)


async def main():

    with SessionLocal() as db:
        email = db.query(Email).order_by(
            Email.id.desc()
        ).first()

        if email is None:
            print("No emails found")
            return

        email_id = email.id
        subject = email.subject
        body = email.body

    print("Subject:", subject)

    existing = get_classification(email_id)

    if existing is not None:
        print("Email already classified.")
        print(existing.model_dump_json(indent=4))
        return

    print("Classifying email with Claude...")

    result = await classify_email(
        subject=subject,
        body=body
    )

    saved = save_classification(
        email_id=email_id,
        classification=result,
        model_used=settings.ANTHROPIC_MODEL
    )

    if saved:
        print("Classification saved successfully.")
    else:
        print("Classification already exists.")

    print(result.model_dump_json(indent=4))


if __name__ == "__main__":
    asyncio.run(main())