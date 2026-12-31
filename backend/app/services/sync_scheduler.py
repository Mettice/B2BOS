"""Runs the email sync in the background while the app is up."""
import asyncio
from app.core.workspace import runtime, sync_interval
import logging
from datetime import datetime, timezone
from app.repositories.sync_repository import read_sync_index
from app.services.conversation_service import NOT_BUSINESS, understand_all_threads
from app.services.draft_service import update_all_drafts
from app.services.follow_up_service import update_all_follow_ups

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import ZohoToken
from app.services.email_ingestion import ingest_emails
from app.services.mailbox_folders import refresh_mailbox_folders
from app.services.neon_usage import project_usage


logger = logging.getLogger(__name__)


def sync_progress() -> dict:
    return {
        "mailbox_failed": runtime().last_failed,
        "paused_for_usage": runtime().paused,
        "checking": runtime().running > 0,
        "last_check": runtime().last_finished.isoformat() if runtime().last_finished else None,
        "interval_minutes": sync_interval()
    }


def get_sync_status() -> dict:
    return {"connected": bool(connected_accounts()), **sync_progress()}


def connected_accounts() -> list[str]:
    with SessionLocal() as db:
        return [row.account_id for row in db.query(ZohoToken.account_id)]


async def sync_all_accounts() -> dict:

    runtime().running += 1

    try:
        results = await _sync_all_accounts()
        runtime().last_failed = any("error" in result for result in results.values())
        return results
    finally:
        runtime().running -= 1
        runtime().last_finished = datetime.now(timezone.utc)


async def _sync_all_accounts() -> dict:
    results = {}

    for account_id in connected_accounts():
        try:
            mailbox = await refresh_mailbox_folders(account_id)
            results[account_id] = await ingest_emails(account_id)
            results[account_id]["mailbox"] = mailbox
            index = read_sync_index(account_id, NOT_BUSINESS)
            results[account_id]["threads"] = await understand_all_threads(
                account_id, index
            )
            results[account_id]["drafts"] = await update_all_drafts(
                account_id, index
            )
            results[account_id]["reminders"] = await update_all_follow_ups(
                account_id, index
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
        interval = sync_interval()

        if interval <= 0:
            runtime().paused = False
            await asyncio.sleep(60)
            continue

        usage = await asyncio.to_thread(project_usage)
        runtime().paused = usage["paused"]
        if not runtime().paused:
            await sync_all_accounts()
        await asyncio.sleep(interval * 60)
