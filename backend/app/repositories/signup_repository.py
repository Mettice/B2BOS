"""Provision a company only after a one-use proof of mailbox ownership."""
from datetime import timedelta
from hashlib import sha256
import os
import secrets
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.passwords import hash_password
from app.core.security import encrypt_token
from app.core.workspace import PRIMARY, Workspace
from app.db.database import prepare_company
from app.db.models import MailboxOwner, Membership, SignupTicket, UserRecord, WorkspaceRecord
from app.repositories import user_repository as users
from app.repositories.workspace_repository import now, operator

TICKET_MINUTES = 10


def digest(value):
    return sha256(value.encode()).hexdigest()


def purge_expired():
    with users.SessionLocal() as db:
        db.query(SignupTicket).filter(SignupTicket.expires_at <= now()).delete()
        outstanding = db.query(SignupTicket.digest).first() is not None
        db.commit()
        return outstanding


def discard(ticket):
    if ticket:
        with users.SessionLocal() as db:
            db.query(SignupTicket).filter_by(digest=digest(ticket)).delete()
            db.commit()


def ensure_available(db, account_id):
    if db.get(MailboxOwner, account_id):
        raise HTTPException(409, "This mailbox is already connected. Sign in or ask the owner for access.")
    value = os.getenv("PUBLIC_SIGNUP_MAX_WORKSPACES", "").strip()
    if value:
        if not value.isdecimal() or len(value) > 9:
            raise HTTPException(503, "Company registration is temporarily unavailable.")
        total = db.query(WorkspaceRecord.id).filter(WorkspaceRecord.id != PRIMARY).count()
        if total >= int(value):
            raise HTTPException(503, "Registration is full. Contact the service administrator.")


def stage(name, email, account_id, access, refresh, expires):
    """Only a random reference goes into the browser's signed session."""
    ticket = secrets.token_urlsafe(32)
    with users.SessionLocal() as db:
        ensure_available(db, account_id)
        db.add(SignupTicket(
            digest=digest(ticket), company=name, email=email, account_id=account_id,
            access_token=encrypt_token(access), refresh_token=encrypt_token(refresh),
            access_expires_at=expires, expires_at=now()+timedelta(minutes=TICKET_MINUTES),
        ))
        db.commit()
    return ticket


def describe(ticket):
    if ticket:
        with users.SessionLocal() as db:
            row = db.query(SignupTicket.email, SignupTicket.company).filter(
                SignupTicket.digest == digest(ticket), SignupTicket.expires_at > now()
            ).first()
            if row:
                known = db.query(UserRecord.id).filter_by(email=row.email).first() is not None
                return dict(email=row.email, company=row.company, existing=known)
    return None


def provision(ticket, email, authenticated, password):
    """Consume the ticket, register the owner and store the connection together."""
    key = uuid4().hex
    new_hash = hash_password(password) if not authenticated else None
    with users.SessionLocal() as db:
        try:
            # Serialize provisioning against the configured company cap on Postgres.
            users.ensure_primary(db)
            db.query(WorkspaceRecord.id).filter_by(id=PRIMARY).with_for_update().one()
            proof = db.get(SignupTicket, digest(ticket))
            if not proof or proof.email != email or proof.expires_at <= now():
                raise HTTPException(409, "This signup expired or was completed. Please start again.")
            if operator(email):
                raise HTTPException(403, "Use your administrator login to manage companies.")
            ensure_available(db, proof.account_id)
            if db.query(SignupTicket).filter_by(digest=proof.digest).delete() != 1:
                raise HTTPException(409, "This signup was already used.")
            if authenticated:
                user = db.query(UserRecord).filter_by(
                    id=authenticated.id, email=email, session_version=authenticated.session_version
                ).with_for_update().first()
                if not user:
                    raise HTTPException(409, "Your sign-in details changed. Please start again.")
            else:
                user = UserRecord(email=email, password_hash=new_hash, session_version=1)
                db.add(user)
                db.flush()
            if db.query(Membership).join(WorkspaceRecord).filter(
                Membership.user_id == user.id, WorkspaceRecord.name == proof.company
            ).first():
                raise HTTPException(409, "You already have a workspace with that name. Choose another name.")
            space = Workspace(key, proof.company, (email,))
            db.add(WorkspaceRecord(id=key, name=space.name, addresses=[email]))
            db.flush()
            db.add(Membership(user_id=user.id, workspace_id=key, role="owner"))
            db.add(MailboxOwner(account_id=proof.account_id, workspace_id=key))
            db.flush()
            # PostgreSQL creates the schema and inserts the first encrypted token
            # using this transaction. SQLite uses a new private file per company.
            prepare_company(db.get_bind(), key, transaction=db, mailbox=dict(
                account_id=proof.account_id, access_token=proof.access_token,
                refresh_token=proof.refresh_token, expires_at=proof.access_expires_at,
            ))
            db.expunge(user)
            db.commit()
            return user, space
        except IntegrityError:
            raise HTTPException(409, "The account or mailbox changed. Please sign in or restart signup.") from None
