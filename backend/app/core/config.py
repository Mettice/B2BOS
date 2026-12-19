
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


settings = Settings()
