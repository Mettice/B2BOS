import logging

import httpx
from fastapi import HTTPException
from app.core.config import settings
from app.integrations.zoho.token_manager import get_valid_access_token


logger = logging.getLogger(__name__)


async def fetch_emails(account_id: str, limit: int = 1, start: int = 1):
    access_token = await get_valid_access_token(account_id)

    url = (
        f"{settings.ZOHO_API_BASE_URL}"
        f"/api/accounts/{account_id}/messages/view"
    )

    headers = {
        "Authorization": f"Zoho-oauthtoken {access_token}"
    }

    params = {
        "limit": limit,
        "start": start,
        "includeto": "true",
        "includesent": "true"
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            url,
            headers=headers,
            params=params
        )

    if response.status_code != 200:
        logger.error(
            "Zoho email list failed with status %s",
            response.status_code
        )
        raise HTTPException(
            status_code=502,
            detail="Failed to retrieve Zoho emails"
        )

    return response.json().get("data", [])



async def fetch_email_content(
    account_id: str,
    message_id: str,
    folder_id: str
) -> str:

    access_token = await get_valid_access_token(account_id)

    url = (
        f"{settings.ZOHO_API_BASE_URL}"
        f"/api/accounts/{account_id}"
        f"/folders/{folder_id}"
        f"/messages/{message_id}/content"
    )

    headers = {
        "Authorization": f"Zoho-oauthtoken {access_token}"
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            url,
            headers=headers
        )

    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Failed to retrieve email content"
        )

    data = response.json().get("data", {})

    return data.get("content", "")
    

async def fetch_email_thread(
    account_id: str,
    thread_id: str,
    limit: int = 50
) -> list:

    access_token = await get_valid_access_token(account_id)

    url = (
        f"{settings.ZOHO_API_BASE_URL}"
        f"/api/accounts/{account_id}/messages/view"
    )

    headers = {
        "Authorization": f"Zoho-oauthtoken {access_token}"
    }

    params = {
        "threadId": thread_id,
        "limit": limit,
        "start": 1,
        "includesent": "true",
        "includearchive": "true",
        "includeto": "true",
        "sortBy": "date",
        "sortorder": "true"
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            url,
            headers=headers,
            params=params
        )

    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Failed to retrieve email thread"
        )

    return response.json().get("data", [])

async def fetch_new_emails(
    account_id: str,
    is_known,
    batch_size: int = 50,
    max_emails: int = 500
) -> list:
    """Fetch emails from newest to oldest until a whole page is already known.

    is_known receives a list of message IDs and returns the ones already
    saved. Stopping at a fully known page, not at the first known email,
    means an email that failed to save last time is picked up again.
    max_emails caps the first sync of a large mailbox.
    """
    if batch_size <= 0 or max_emails <= 0:
        raise ValueError("Limits must be positive")

    start = 1
    new_emails = []
    seen_ids = set()

    while len(new_emails) < max_emails:

        page = await fetch_emails(
            account_id,
            limit=batch_size,
            start=start
        )

        if not page:
            break

        page_ids = [str(email["messageId"]) for email in page]
        known_ids = is_known(page_ids)

        unknown = [
            email for email in page
            if str(email["messageId"]) not in known_ids
            and str(email["messageId"]) not in seen_ids
        ]

        for email in unknown:
            seen_ids.add(str(email["messageId"]))

        new_emails.extend(unknown[:max_emails - len(new_emails)])

        if not unknown or len(page) < batch_size:
            break

        start += batch_size

    return new_emails


async def fetch_paginated_emails(
    account_id: str,
    batch_size: int = 50,
    max_emails: int = 200
):
    if batch_size <= 0 or max_emails <= 0:
        raise ValueError("Limits must be positive")

    start = 1
    all_emails = []
    seen_ids = set()

    while len(all_emails) < max_emails:

        limit = min(
            batch_size,
            max_emails - len(all_emails)
        )

        emails = await fetch_emails(
            account_id,
            limit=limit,
            start=start
        )

        if not emails:
            break

        for email in emails:
            message_id = email["messageId"]

            if message_id not in seen_ids:
                seen_ids.add(message_id)
                all_emails.append(email)

        if len(emails) < limit:
            break

        start += limit

    return all_emails