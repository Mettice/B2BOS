import secrets
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import urlencode
import httpx
from fastapi import HTTPException
from app.core.config import settings


ZOHO_SCOPES = [
    "ZohoMail.accounts.READ",
    "ZohoMail.messages.READ",
    "ZohoMail.folders.READ",
    "ZohoMail.messages.CREATE",
]


def generate_oauth_url(*, verifier=None):
    state = secrets.token_urlsafe(32)

    params = {
        "client_id":settings.ZOHO_CLIENT_ID,
        "response_type":"code",
        "redirect_uri":settings.ZOHO_REDIRECT_URI,
        "scope":",".join(ZOHO_SCOPES),
        "access_type":"offline",
        "prompt":"consent",
        "state":state
    }

    if verifier:
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        params.update(code_challenge=challenge, code_challenge_method="S256")

    authorization_url = (
        f"{settings.ZOHO_ACCOUNTS_URL}/oauth/v2/auth?"
        f"{urlencode(params)}"
    )

    return authorization_url, state


async def exchange_zoho_code(code, *, verifier=None):
    """Use only the configured Zoho region. Never follow a callback-supplied host."""
    form = dict(code=code, client_id=settings.ZOHO_CLIENT_ID,
                client_secret=settings.ZOHO_CLIENT_SECRET, redirect_uri=settings.ZOHO_REDIRECT_URI,
                grant_type="authorization_code")
    if verifier:
        form["code_verifier"] = verifier
    error = HTTPException(502, "Zoho could not verify the mailbox. Please reconnect.")
    try:
        async with httpx.AsyncClient() as client:
            token = await client.post(f"{settings.ZOHO_ACCOUNTS_URL}/oauth/v2/token", data=form)
            if token.status_code != 200:
                raise error
            data = token.json()
            access = data["access_token"]
            lifetime = int(data["expires_in"])
            if not access or lifetime <= 0:
                raise error
            response = await client.get(
                f"{settings.ZOHO_API_BASE_URL}/api/accounts",
                headers={"Authorization": f"Zoho-oauthtoken {access}"},
            )
            if response.status_code != 200:
                raise error
            accounts = response.json()["data"]
            if not isinstance(accounts, list) or not accounts:
                raise error
            expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=lifetime)
            return accounts, access, data.get("refresh_token"), expires
    except (httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError):
        raise error from None

