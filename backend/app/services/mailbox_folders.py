"""Read-only provider folder snapshots. Drafts never enter the AI pipeline."""
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import load_only

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import MailboxSnapshot, Email
from app.integrations.zoho.token_manager import get_valid_access_token

MAX_MESSAGES = 500
STANDARD = {"inbox", "sent", "drafts"}


def message_read_state(message):
    """Normalize Zoho's status field; never infer read state from status2.

    Unknown/older snapshot values stay unknown, rather than looking read.
    """
    if isinstance(message.get('isRead'), bool):
        return 'read' if message['isRead'] else 'unread'
    if isinstance(message.get('unread'), bool):
        return 'unread' if message['unread'] else 'read'
    value=str(message.get('status','')).strip().lower()
    return {'0':'unread','1':'read','unread':'unread','read':'read'}.get(value,'unknown')


async def _get(account_id, path, params=None):
    token = await get_valid_access_token(account_id)
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{settings.ZOHO_API_BASE_URL}/api/accounts/{account_id}/{path}",
            headers={"Authorization": f"Zoho-oauthtoken {token}"}, params=params,
        )
    if response.status_code in (401, 403):
        raise HTTPException(403, "Reconnect Zoho to grant folder-read access.")
    if response.status_code != 200:
        raise HTTPException(502, "Zoho folders could not be refreshed.")
    payload = response.json()
    if payload.get("status", {}).get("code", 200) != 200:
        raise HTTPException(502, "Zoho folders could not be refreshed. Reconnect if access was not granted.")
    return payload.get("data", [])


def get_mailbox_snapshots():
    with SessionLocal() as db:
        return [{"account_id": row.account_id, "folders": row.folders,
                 "problem": row.problem, "refreshed_at": str(row.refreshed_at) if row.refreshed_at else None}
                for row in db.query(MailboxSnapshot).all()]


async def refresh_mailbox_folders(account_id):
    """Keep the last complete snapshot if any provider call fails. GET only."""
    try:
        folders = await _get(account_id, "folders")
        saved = []
        locations = {}
        for folder in folders:
            kind = str(folder.get("folderType", "")).lower()
            # Custom folders may also have type Inbox; only /Inbox is the main inbox.
            path = folder.get("path", "")
            is_standard = kind in STANDARD and (kind != "inbox" or path.lower() == "/inbox")
            item = {"id": str(folder["folderId"]), "name": folder.get("folderName", "Folder"),
                    "type": kind if is_standard else "custom", "provider_type": kind, "path": path,
                    "messages": [], "complete": False, "available": is_standard}
            if is_standard:
                start = 1
                while len(item["messages"]) < MAX_MESSAGES:
                    before = len(item["messages"])
                    batch = await _get(account_id, "messages/view", {
                        "folderId": item["id"], "start": start, "limit": 100,
                        "includeto": "true", "includesent": "true", "sortBy": "date", "sortorder": "false",
                    })
                    seen = {m["message_id"] for m in item["messages"]}
                    for message in batch:
                        message_id = str(message["messageId"])
                        if message_id in seen:
                            continue
                        seen.add(message_id)
                        item["messages"].append({
                            "message_id": message_id, "thread_id": str(message.get("threadId") or message_id),
                            "sender": message.get("fromAddress", ""), "recipient": message.get("toAddress", ""),
                            "subject": message.get("subject") or "(No subject)",
                            "summary": message.get("summary", ""),
                            "read_state": message_read_state(message),
                            "received_at": datetime.fromtimestamp(int(message.get("receivedTime") or message.get("sentDateInGMT") or 0)/1000, tz=timezone.utc).isoformat(),
                        })
                        locations[message_id] = item["id"]
                    if len(batch) < 100:
                        item["complete"] = True
                        break
                    if len(item["messages"]) == before:
                        break
                    start += 100
            saved.append(item)
        with SessionLocal() as db:
            row = db.get(MailboxSnapshot, account_id, options=[
                load_only(MailboxSnapshot.account_id)
            ]) or MailboxSnapshot(account_id=account_id)
            row.folders = saved
            row.problem = None
            row.refreshed_at = datetime.now(timezone.utc).replace(tzinfo=None)
            db.add(row)
            # Reconcile known folder moves without re-importing or changing content.
            for email in db.query(Email).options(
                load_only(Email.message_id, Email.folder_id)
            ).filter(Email.account_id == account_id, Email.message_id.in_(locations)):
                email.folder_id = locations[email.message_id]
            db.commit()
        return {"folders": len(saved), "messages": len(locations)}
    except Exception as error:
        problem = error.detail if isinstance(error, HTTPException) else "Folder refresh failed. Try again after checking the mailbox connection."
        with SessionLocal() as db:
            row = db.get(MailboxSnapshot, account_id, options=[
                load_only(MailboxSnapshot.account_id)
            ]) or MailboxSnapshot(account_id=account_id, folders=[])
            row.problem = problem
            db.add(row)
            db.commit()
        return {"problem": problem}


def get_folder_message(account_id, folder_id, message_id):
    with SessionLocal() as db:
        row = db.get(MailboxSnapshot, account_id)
        if row:
            for folder in row.folders:
                if folder["id"] == folder_id:
                    return next((message for message in folder["messages"] if message["message_id"] == message_id), None)
    return None
