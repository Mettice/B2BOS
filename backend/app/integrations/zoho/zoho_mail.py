import secrets
from urllib.parse import urlencode
from app.core.config import settings


ZOHO_SCOPES = [
    "ZohoMail.accounts.READ",
    "ZohoMail.messages.READ"
    
]
ZOHO_SCOPES.append("ZohoMail.folders.READ")
ZOHO_SCOPES.append("ZohoMail.messages.CREATE")
def generate_oauth_url():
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

    authorization_url = (
        f"{settings.ZOHO_ACCOUNTS_URL}/oauth/v2/auth?"
        f"{urlencode(params)}"
    )

    return authorization_url, state

