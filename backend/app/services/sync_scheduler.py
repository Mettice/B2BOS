"""Runs the email sync in the background while the app is up."""
import asyncio
import logging
from datetime import datetime, timezone
from app.services.conversation_service import understand_all_threads
from app.services.draft_service import update_all_drafts
from app.services.follow_up_service import update_all_follow_ups

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import ZohoToken
from app.services.email_ingestion import ingest_emails
from app.services.mailbox_folders import refresh_mailbox_folders


logger = logging.getLogger(__name__)

_syncs_running = 0
_last_finished: datetime | None = None
_last_failed = False


def get_sync_status() -> dict:
    return {
        "connected": bool(connected_accounts()),
        "mailbox_failed": _last_failed,
        "checking": _syncs_running > 0,
        "last_check": _last_finished.isoformat() if _last_finished else None,
        "interval_minutes": settings.EMAIL_SYNC_INTERVAL_MINUTES
    }


def connected_accounts() -> list[str]:
    with SessionLocal() as db:
        return [row.account_id for row in db.query(ZohoToken.account_id)]


async def sync_all_accounts() -> dict:
    global _syncs_running, _last_finished, _last_failed

    _syncs_running += 1

    try:
        results = await _sync_all_accounts()
        _last_failed = any("error" in result for result in results.values())
        return results
    finally:
        _syncs_running -= 1
        _last_finished = datetime.now(timezone.utc)


async def _sync_all_accounts() -> dict:
    results = {}

    for account_id in connected_accounts():
        try:
            mailbox = await refresh_mailbox_folders(account_id)
            results[account_id] = await ingest_emails(account_id)
            results[account_id]["mailbox"] = mailbox
            results[account_id]["threads"] = await understand_all_threads(
                account_id
            )
            results[account_id]["drafts"] = await update_all_drafts(
                account_id
            )
            results[account_id]["reminders"] = await update_all_follow_ups(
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
