from app.db.database import DirectorySession as SessionLocal
from app.db.models import UserRecord, Membership, WorkspaceRecord
from app.core.workspace import PRIMARY, current, primary


def ensure_primary(db):
    """Grant original users access once. Never infer primary access for future guests."""
    if db.get(WorkspaceRecord, PRIMARY) is not None:
        return
    workspace = primary()
    db.add(WorkspaceRecord(id=PRIMARY, name=workspace.name, addresses=list(workspace.addresses)))
    db.flush()
    for (user_id,) in db.query(UserRecord.id):
        db.add(Membership(user_id=user_id, workspace_id=PRIMARY, role="member"))


def get_active_member(email):
    with SessionLocal() as db:
        return db.query(UserRecord.id).join(Membership).filter(
            Membership.workspace_id == current().id, UserRecord.email == email.strip().lower()
        ).first()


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
        ensure_primary(db)
        user = db.query(UserRecord).filter_by(email=email).first()
        created = user is None

        if user is None:
            user = UserRecord(
                email=email, password_hash=password_hash, session_version=1
            )
            db.add(user)
            db.flush()
            db.add(Membership(workspace_id=PRIMARY, user_id=user.id, role="member"))
        else:
            user.password_hash = password_hash
            # Signs this user out everywhere.
            user.session_version += 1

        db.commit()

    return created


def delete_user(email: str) -> bool:
    with SessionLocal() as db:
        user = db.query(UserRecord).filter_by(email=email.strip().lower()).first()
        if not user:
            return False
        db.query(Membership).filter_by(user_id=user.id).delete()
        db.delete(user)
        db.commit()

    return True


def list_users() -> list[str]:
    with SessionLocal() as db:
        return [row.email for row in db.query(UserRecord.email)]
