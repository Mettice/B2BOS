from app.db.database import SessionLocal
from app.db.models import UserRecord


def get_user(user_id: int) -> UserRecord | None:
    with SessionLocal() as db:
        return db.get(UserRecord, user_id)


def get_user_by_email(email: str) -> UserRecord | None:
    with SessionLocal() as db:
        return db.query(UserRecord).filter_by(
            email=email.strip().lower()
        ).first()


def save_user(email: str, password_hash: str) -> bool:
    """Create a user or change the password. True when the user is new."""
    email = email.strip().lower()

    with SessionLocal() as db:
        user = db.query(UserRecord).filter_by(email=email).first()

        if user is None:
            db.add(UserRecord(
                email=email, password_hash=password_hash, session_version=1
            ))
        else:
            user.password_hash = password_hash
            # Signs this user out everywhere.
            user.session_version += 1

        db.commit()

    return user is None


def delete_user(email: str) -> bool:
    with SessionLocal() as db:
        deleted = db.query(UserRecord).filter_by(
            email=email.strip().lower()
        ).delete()
        db.commit()

    return bool(deleted)


def list_users() -> list[str]:
    with SessionLocal() as db:
        return [row.email for row in db.query(UserRecord.email)]
