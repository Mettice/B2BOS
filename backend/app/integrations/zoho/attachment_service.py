import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.integrations.zoho.token_manager import get_valid_access_token


MAX_FILE_SIZE = 10 * 1024 * 1024


def _message_url(account_id: str, folder_id: str, message_id: str) -> str:
    return (
        f"{settings.ZOHO_API_BASE_URL}/api/accounts/{account_id}"
        f"/folders/{folder_id}/messages/{message_id}"
    )


async def fetch_attachment_list(
    account_id: str, folder_id: str, message_id: str
) -> list[dict]:
    """The files of an email. Pictures inside the text are left out."""
    access_token = await get_valid_access_token(account_id)

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{_message_url(account_id, folder_id, message_id)}"
            "/attachmentinfo",
            headers={"Authorization": f"Zoho-oauthtoken {access_token}"}
        )

    if response.status_code != 200:
        raise HTTPException(
            status_code=502, detail="Failed to retrieve the attachment list"
        )

    data = response.json().get("data") or {}

    return [
        {
            "attachment_id": str(item["attachmentId"]),
            "name": item.get("attachmentName") or "file",
            "size": int(item.get("attachmentSize") or 0)
        }
        for item in data.get("attachments") or []
    ]


async def fetch_attachment(
    account_id: str, folder_id: str, message_id: str, attachment_id: str
) -> bytes:
    access_token = await get_valid_access_token(account_id)
    content = bytearray()

    async with httpx.AsyncClient(timeout=60) as client:
        async with client.stream(
            "GET",
            f"{_message_url(account_id, folder_id, message_id)}"
            f"/attachments/{attachment_id}",
            headers={
                "Authorization": f"Zoho-oauthtoken {access_token}",
                # Without this Zoho answers with status 406.
                "Accept": "application/octet-stream"
            }
        ) as response:
            if response.status_code != 200:
                raise HTTPException(
                    status_code=502, detail="Failed to download the file"
                )

            async for chunk in response.aiter_bytes():
                content += chunk

                if len(content) > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413, detail="The file is too large"
                    )

    return bytes(content)
