"""Runs the email sync in the background while the app is up."""
import asyncio
import logging
from app.services.conversation_service import understand_all_threads
from app.services.draft_service import update_all_drafts

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import ZohoToken
from app.services.email_ingestion import ingest_emails


logger = logging.getLogger(__name__)


def connected_accounts() -> list[str]:
    with SessionLocal() as db:
        return [row.account_id for row in db.query(ZohoToken.account_id)]


async def sync_all_accounts() -> dict:
    results = {}

    for account_id in connected_accounts():
        try:
            results[account_id] = await ingest_emails(account_id)
            results[account_id]["threads"] = await understand_all_threads(
                account_id
            )
            results[account_id]["drafts"] = await update_all_drafts(
                account_id
            )
            logger.info("Email sync for %s: %s", account_id, results[account_id])

        except Exception as exc:
            results[account_id] = {"error": type(exc).__name__}
            logger.error(
                "Email sync failed for %s: %s",
                account_id,
                type(exc).__name__
            )

    return results


async def run_email_sync_forever() -> None:
    while True:
        interval = settings.EMAIL_SYNC_INTERVAL_MINUTES

        if interval <= 0:
            await asyncio.sleep(60)
            continue

        await sync_all_accounts()
        await asyncio.sleep(interval * 60)
