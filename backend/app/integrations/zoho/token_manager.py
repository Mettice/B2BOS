import httpx

from datetime import datetime, timedelta, timezone
from fastapi import HTTPException

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import ZohoToken
from app.core.security import encrypt_token, decrypt_token


async def get_valid_access_token(account_id: str) -> str:

    with SessionLocal() as db:

        token = db.query(ZohoToken).filter_by(
            account_id=account_id
        ).first()

        if not token:
            raise HTTPException(
                status_code=404,
                detail="Zoho account not found"
            )

        current_time = datetime.now(
            timezone.utc
        ).replace(tzinfo=None)

        # Check whether the access token is still valid
        if token.expires_at > current_time + timedelta(seconds=60):
            return decrypt_token(token.access_token)

        # Decrypt the refresh token
        refresh_token = decrypt_token(token.refresh_token)

        # Request a new access token from Zoho
        async with httpx.AsyncClient(timeout=30) as client:

            response = await client.post(
                f"{settings.ZOHO_ACCOUNTS_URL}/oauth/v2/token",
                data={
                    "refresh_token": refresh_token,
                    "client_id": settings.ZOHO_CLIENT_ID,
                    "client_secret": settings.ZOHO_CLIENT_SECRET,
                    "grant_type": "refresh_token"
                }
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Failed to refresh Zoho access token"
            )

        token_data = response.json()

        new_access_token = token_data.get("access_token")
        expires_in = token_data.get("expires_in")

        if not new_access_token or not expires_in:
            raise HTTPException(
                status_code=502,
                detail="Invalid token response from Zoho"
            )

        # Encrypt the new access token
        token.access_token = encrypt_token(new_access_token)

        # Calculate the new expiration time
        token.expires_at = (
            datetime.now(timezone.utc)
            + timedelta(seconds=int(expires_in))
        ).replace(tzinfo=None)

        # Preserve or update the refresh token
        if token_data.get("refresh_token"):
            token.refresh_token = encrypt_token(
                token_data["refresh_token"]
            )

        # Save updated credentials
        db.commit()

        return new_access_token