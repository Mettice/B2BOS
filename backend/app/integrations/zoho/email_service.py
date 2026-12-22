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
        "includeto": "true"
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