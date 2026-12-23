
import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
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

    # Names shown on the page. Set them in .env, not in the code.
    APP_NAME = os.getenv("APP_NAME") or "B2BOS"
    COMPANY_NAME = os.getenv("COMPANY_NAME") or ""

    # How often new emails are fetched in the background, in minutes.
    # Set to 0 to turn the automatic sync off.
    EMAIL_SYNC_INTERVAL_MINUTES = float(
        os.getenv("EMAIL_SYNC_INTERVAL_MINUTES", "15")
    )


settings = Settings()
