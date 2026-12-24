"""Manage who can sign in. Run from backend/:

    python -m app.users add name@example.com      (also changes a password)
    python -m app.users remove name@example.com
    python -m app.users list
"""
import sys
from getpass import getpass

from app.core.passwords import MIN_LENGTH, hash_password
from app.db.database import Base, engine
from app.repositories.user_repository import (
    delete_user,
    list_users,
    save_user
)


def add(email: str) -> str:
    if "@" not in email:
        return "That is not an email address."

    password = getpass(f"Password, at least {MIN_LENGTH} characters: ")

    if len(password) < MIN_LENGTH:
        return f"Too short. Use at least {MIN_LENGTH} characters."

    if getpass("The same password again: ") != password:
        return "The two passwords are different. Nothing was saved."

    new = save_user(email, hash_password(password))

    return f"{email} can sign in." if new else f"New password for {email}."


def main(arguments: list[str]) -> str:
    Base.metadata.create_all(bind=engine)

    if arguments == ["list"]:
        return "\n".join(list_users()) or "Nobody can sign in yet."

    if len(arguments) == 2 and arguments[0] == "add":
        return add(arguments[1])

    if len(arguments) == 2 and arguments[0] == "remove":
        return (
            f"{arguments[1]} can no longer sign in."
            if delete_user(arguments[1]) else "There is no such user."
        )

    return __doc__


if __name__ == "__main__":
    print(main(sys.argv[1:]))
