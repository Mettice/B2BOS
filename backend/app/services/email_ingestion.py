import logging

from app.integrations.zoho.email_service import (
    fetch_email_content,
    fetch_paginated_emails
)
from app.services.email_parser import clean_email_body
from app.repositories.email_repository import save_email
from app.schemas.email import IncomingEmail
from datetime import datetime, timezone


logger = logging.getLogger(__name__)


async def ingest_emails(
    account_id: str,
    limit: int = 50,
    batch_size: int = 50
) -> dict:

    emails = await fetch_paginated_emails(
        account_id=account_id,
        batch_size=batch_size,
        max_emails=limit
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
            thread_id = email.get("threadId")
            received_time = email.get("receivedTime")

            received_at = (
                datetime.fromtimestamp(
                    int(received_time) / 1000,
                    tz=timezone.utc
                ).replace(tzinfo=None)
                if received_time is not None else None
            )

            body = await fetch_email_content(
                account_id=account_id,
                message_id=message_id,
                folder_id=folder_id
            )

            clean_body = clean_email_body(body)

            validated_email = IncomingEmail(
                account_id=account_id,
                message_id=message_id,
                folder_id=folder_id,
                thread_id=str(thread_id) if thread_id is not None else None,
                sender=email["fromAddress"],
                subject=email.get("subject") or "",
                body=clean_body,
                received_at=received_at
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