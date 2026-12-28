"""Generate private first-account settings for a Render service without Shell.

Run locally: python tools/render_login_setup.py
No database is read or changed. No network request is made.
"""
from getpass import getpass
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.passwords import MIN_LENGTH, hash_password


START_COMMAND = (
    'python -c "import os; from app.db.database import Base, engine; '
    'import app.db.models; '
    'from app.repositories.user_repository import list_users, save_user; '
    'Base.metadata.create_all(bind=engine); '
    'list_users() or save_user(os.environ[\'INITIAL_ADMIN_EMAIL\'], '
    'os.environ[\'INITIAL_ADMIN_PASSWORD_HASH\'])" '
    '&& uvicorn app.main:app --host 0.0.0.0 --port $PORT'
)


def build_settings(email: str, password: str, confirmation: str) -> dict[str, str]:
    email = email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Enter a complete email address.")
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Use a password with at least {MIN_LENGTH} characters.")
    if password != confirmation:
        raise ValueError("The two passwords do not match. Nothing was generated.")
    return {
        "INITIAL_ADMIN_EMAIL": email,
        "INITIAL_ADMIN_PASSWORD_HASH": hash_password(password),
    }


def main() -> int:
    try:
        email = input("Email for the app login: ")
        password = getpass(f"New app password (at least {MIN_LENGTH} characters): ")
        confirmation = getpass("Confirm the app password: ")
        settings = build_settings(email, password, confirmation)
    except (ValueError, EOFError, KeyboardInterrupt) as error:
        print(str(error) or "Cancelled. Nothing was generated.", file=sys.stderr)
        return 1
    print("\nAdd these as private environment variables on your Render service.")
    print("Keep this output private. It contains a password hash, not the password.\n")
    for key, value in settings.items():
        print(f"{key}={value}")
    print("\nWith Root Directory set to backend, use this Start Command:\n")
    print(START_COMMAND)
    print("\nRedeploy, open your service URL at /login, and use the email and password you chose.")
    print("Existing accounts are never overwritten. This creates a first account only in an empty user database.")
    print("If you use SQLite on Free Render, restarts can erase all app data; these settings restore only this login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
