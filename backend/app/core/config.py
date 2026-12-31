
import os
from pathlib import Path
from dotenv import load_dotenv

# Existing environment and backend .env take precedence over CLI-pulled values.
load_dotenv()
load_dotenv(Path(__file__).resolve().parents[3] / ".env.local", override=False)


class Settings:
    @property
    def public_signup_enabled(self):
        # New mailboxes can incur shared sync and AI costs. Enable explicitly.
        return os.getenv("PUBLIC_SIGNUP_ENABLED", "false").strip().lower() == "true" and all((
            self.ZOHO_ACCOUNTS_URL, self.ZOHO_API_BASE_URL, self.ZOHO_REDIRECT_URI,
            self.ZOHO_CLIENT_ID, self.ZOHO_CLIENT_SECRET,
        ))

    ZOHO_CLIENT_ID = os.getenv("ZOHO_CLIENT_ID")
    ZOHO_CLIENT_SECRET = os.getenv("ZOHO_CLIENT_SECRET")
    ZOHO_REDIRECT_URI = os.getenv("ZOHO_REDIRECT_URI")
    ZOHO_ACCOUNTS_URL = os.getenv("ZOHO_ACCOUNTS_URL")
    ZOHO_API_BASE_URL = os.getenv("ZOHO_API_BASE_URL")
    SESSION_SECRET=os.getenv("SESSION_SECRET")
    TOKEN_ENCRYPTION_KEY = os.getenv("TOKEN_ENCRYPTION_KEY")
    ANTHROPIC_API_KEY=os.getenv("ANTHROPIC_API_KEY")
    ANTHROPIC_MODEL=os.getenv("ANTHROPIC_MODEL")

    # Model that writes the replies. Uses ANTHROPIC_MODEL when not set.
    ANTHROPIC_DRAFT_MODEL = (
        os.getenv("ANTHROPIC_DRAFT_MODEL") or ANTHROPIC_MODEL
    )

    # Where the data lives. A server needs a folder that survives restarts.
    DATABASE_URL = os.getenv("DATABASE_URL") or "sqlite:///./b2bos.db"

    # Set ONLINE=true on the server: the login then only travels over HTTPS.
    ONLINE = (os.getenv("ONLINE") or "").strip().lower() == "true"

    # Names shown on the page. Set them in .env, not in the code.
    APP_NAME = os.getenv("APP_NAME") or "B2BOS"
    COMPANY_NAME = os.getenv("COMPANY_NAME") or ""

    # How often new emails are fetched in the background, in minutes.
    # Set to 0 to turn the automatic sync off.
    EMAIL_SYNC_INTERVAL_MINUTES = float(
        os.getenv("EMAIL_SYNC_INTERVAL_MINUTES", "15")
    )


def check_session_secret(secret: str | None) -> None:
    """A weak secret would let anyone sign in, so refuse to start."""
    if len(secret or "") < 32:
        raise RuntimeError(
            "SESSION_SECRET in .env is missing or shorter than 32 "
            "characters. Create one with: python -c \"import secrets; "
            "print(secrets.token_urlsafe(48))\""
        )


settings = Settings()
