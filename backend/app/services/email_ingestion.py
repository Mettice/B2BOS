import asyncio
import logging
from datetime import datetime, timezone
from app.services.email_parser import clean_email_body, clean_email_header,parse_email

from app.integrations.zoho.email_service import (
    fetch_email_content,
    fetch_new_emails
)
from app.repositories.email_repository import (
    get_known_message_ids,
    save_email
)
from app.schemas.email import IncomingEmail
from app.services.mailbox_folders import get_mailbox_snapshots


logger = logging.getLogger(__name__)

# Stops two syncs from running at the same time.
_sync_lock = asyncio.Lock()


async def ingest_emails(
    account_id: str,
    limit: int = 500,
    batch_size: int = 50
) -> dict:
    """Save emails that arrived since the last sync.

    Only new emails are fetched in full, so a sync with nothing new costs
    one page of the email list.
    """
    async with _sync_lock:
        emails = await fetch_new_emails(
            account_id=account_id,
            is_known=lambda ids: get_known_message_ids(account_id, ids),
            batch_size=batch_size,
            max_emails=limit
        )

        summary = {
            "retrieved": len(emails),
            "saved": 0,
            "skipped": 0,
            "failed": 0
        }

        excluded={f['id'] for a in get_mailbox_snapshots() if a['account_id']==account_id for f in a['folders'] if f.get('provider_type', f['type']) in {'drafts','trash','spam','templates','outbox'}}
        for email in emails:
            if str(email.get('folderId')) in excluded:
                summary['skipped'] += 1
                continue
            try:
                await _save_one(account_id, email, summary)

            except Exception as exc:
                summary["failed"] += 1

                logger.exception(
                    "Email ingestion failed for message %s: %s",
                    email.get("messageId"),
                    exc
                )

        return summary


async def _save_one(account_id: str, email: dict, summary: dict) -> None:
    message_id = str(email["messageId"])
    folder_id = str(email["folderId"])
    thread_id = email.get("threadId") or message_id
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
    parsed = parse_email(body, email.get("subject") or "")
    validated_email = IncomingEmail(
        account_id=account_id,
        message_id=message_id,
        folder_id=folder_id,
        thread_id=str(thread_id) if thread_id is not None else None,
        sender=email["fromAddress"],
        recipient=clean_email_header(email.get("toAddress")),
        subject=email.get("subject") or "",
        body=clean_email_body(body),
        message_text=parsed.text,
        needs_review=parsed.needs_review,
        received_at=received_at
    )

    if save_email(validated_email):
        summary["saved"] += 1
    else:
        summary["skipped"] += 1
