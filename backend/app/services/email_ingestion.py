import logging

from app.integrations.zoho.email_service import fetch_emails, fetch_email_content
from app.services.email_parser import clean_email_body
from app.repositories.email_repository import save_email
from app.schemas.email import WivaEmail


logger = logging.getLogger(__name__)


async def ingest_emails(
    account_id: str,
    limit: int = 5
) -> dict:

    emails = await fetch_emails(
        account_id=account_id,
        limit=limit
    )

    summary = {
        "retrieved": len(emails),
        "saved": 0,
        "skipped": 0,
        "failed": 0
    }

    for email in emails:
        try:
            message_id = str(email["messageId"])
            folder_id = str(email["folderId"])

            body = await fetch_email_content(
                account_id=account_id,
                message_id=message_id,
                folder_id=folder_id
            )

            clean_body = clean_email_body(body)

            validated_email = WivaEmail(
                account_id=account_id,
                message_id=message_id,
                folder_id=folder_id,
                sender=email["fromAddress"],
                subject=email.get("subject") or "",
                body=clean_body
            )

            saved = save_email(validated_email)

            if saved:
                summary["saved"] += 1
            else:
                summary["skipped"] += 1

        except Exception as exc:
            summary["failed"] += 1

            logger.error(
                "Email ingestion failed for message %s: %s",
                email.get("messageId"),
                type(exc).__name__
            )

    return summary