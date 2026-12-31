"""The shared directory stores access grants. Business data uses company sessions."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
import secrets
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.passwords import MIN_LENGTH, hash_password
from app.core.workspace import PRIMARY, Workspace, primary, current
from app.db.database import prepare_company
from app.db.models import (
    UserRecord, WorkspaceRecord, Membership, Invitation, MailboxOwner, ZohoToken,
)
from app.repositories import user_repository as users


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def operator(email):
    configured = os.getenv("WORKSPACE_ADMIN_EMAIL") or os.getenv("INITIAL_ADMIN_EMAIL")
    return bool(configured and configured.strip().lower() == email.lower())


def company(row):
    if row.id == PRIMARY:
        return primary()
    return Workspace(row.id, row.name, tuple(row.addresses))


def role_for(email, key, role):
    return "owner" if key == PRIMARY and operator(email) else role


def initialize():
    with users.SessionLocal() as db:
        users.ensure_primary(db)
        for (account,) in db.query(ZohoToken.account_id):
            reserve_mailbox(db, account, PRIMARY)
        db.commit()
        spaces = [company(row) for row in db.query(WorkspaceRecord)]
        root = db.get_bind()
    for space in spaces:
        if space.id != PRIMARY:
            prepare_company(root, space.id)
    return spaces


def reserve_mailbox(db, account, key):
    owner = db.get(MailboxOwner, account)
    if owner is None:
        db.add(MailboxOwner(account_id=account, workspace_id=key))
    elif owner.workspace_id != key:
        raise HTTPException(409, "This mailbox already belongs to a different workspace.")


def claim_mailbox(account):
    with users.SessionLocal() as db:
        reserve_mailbox(db, account, current().id)
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "Mailbox registration changed. Try again.")


def memberships(user_id):
    with users.SessionLocal() as db:
        pairs = db.query(WorkspaceRecord, Membership.role).join(Membership).filter(
            Membership.user_id == user_id
        ).order_by(WorkspaceRecord.name, WorkspaceRecord.id)
        return [(company(row), role) for row, role in pairs]


def resolve(session):
    user_id, key = session.get("user_id"), session.get("workspace")
    if not user_id or not key:
        return None
    with users.SessionLocal() as db:
        row = db.query(UserRecord.email, UserRecord.created_at, Membership.role, WorkspaceRecord).select_from(
            Membership
        ).join(UserRecord, UserRecord.id == Membership.user_id).join(
            WorkspaceRecord, WorkspaceRecord.id == Membership.workspace_id
        ).filter(Membership.user_id == user_id, Membership.workspace_id == key,
                 UserRecord.session_version == session.get("session_version")).first()
        if row is None or session.get("identity") != row.created_at.isoformat():
            return None
        return company(row.WorkspaceRecord), row.email, role_for(row.email, key, row.role)


def create_workspace(user_id, name, addresses):
    key = uuid4().hex
    space = Workspace(key, name, tuple(addresses))
    with users.SessionLocal() as db:
        prepare_company(db.get_bind(), key, transaction=db)
        db.add(WorkspaceRecord(id=key, name=name, addresses=addresses))
        db.flush()
        db.add(Membership(user_id=user_id, workspace_id=key, role="owner"))
        db.commit()
    return space


def roster():
    key = current().id
    with users.SessionLocal() as db:
        members = [dict(id=uid, email=email, role=role_for(email,key,role))
                   for uid,email,role in db.query(UserRecord.id, UserRecord.email, Membership.role)
                   .join(Membership).filter(Membership.workspace_id == key).order_by(UserRecord.email)]
        invites = [dict(id=i.id, email=i.email, role=i.role, expires=i.expires_at.isoformat()+"Z")
                   for i in db.query(Invitation).filter(Invitation.workspace_id == key,
                                                        Invitation.expires_at > now())]
        return dict(members=members, invites=invites)


def invite(email, role):
    key = current().id
    code = secrets.token_urlsafe(32)
    with users.SessionLocal() as db:
        exists = db.query(Membership).join(UserRecord).filter(
            Membership.workspace_id == key, UserRecord.email == email
        ).first()
        if exists:
            raise HTTPException(409, "Already a member of this company.")
        db.query(Invitation).filter_by(workspace_id=key, email=email).delete()
        db.add(Invitation(id=uuid4().hex, workspace_id=key, email=email, role=role,
                          digest=sha256(code.encode()).hexdigest(), expires_at=now()+timedelta(days=2)))
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "Another invitation was just issued.")
    return code


def accept(code, email, password, authenticated):
    # Existing users must already have proved their password. Credentials are
    # never changed by an invitation. Delete and grant access in one transaction.
    error = HTTPException(400, "Check the invitation, email and password. Ask the owner for a new link if needed.")
    digest = sha256(code.encode()).hexdigest()
    with users.SessionLocal() as db:
        invitation = db.query(Invitation).filter_by(digest=digest, email=email).first()
        if not invitation or invitation.expires_at <= now():
            raise error
        uid = authenticated.id if authenticated else None
        # Public workspace owners can issue invitations. A link must never
        # create the identity reserved for the deployment administrator.
        if not uid and operator(email):
            raise error
        if not uid and len(password) < MIN_LENGTH:
            raise HTTPException(400, f"Use a password of at least {MIN_LENGTH} characters.")
        key, role = invitation.workspace_id, invitation.role
        if db.query(Invitation).filter_by(digest=digest).delete() != 1:
            raise error
        try:
            if not uid:
                user = UserRecord(email=email, password_hash=hash_password(password), session_version=1)
                db.add(user)
                db.flush()
                uid = user.id
            elif not db.query(UserRecord.id).filter_by(
                    id=uid, email=email, session_version=authenticated.session_version).first():
                raise error
            db.add(Membership(user_id=uid, workspace_id=key, role=role))
            db.commit()
        except IntegrityError:
            raise error
    return users.get_user(uid), key


def revoke(invite_id):
    with users.SessionLocal() as db:
        if not db.query(Invitation).filter_by(id=invite_id, workspace_id=current().id).delete():
            raise HTTPException(404, "Invitation no longer available.")
        db.commit()


def remove_member(user_id, actor, *, admin=False):
    key = current().id
    with users.SessionLocal() as db:
        # Serialize owner changes with a simultaneous company handoff.
        grants = db.query(Membership).filter_by(workspace_id=key).with_for_update().all()
        if not any(g.user_id == actor for g in grants):
            raise HTTPException(403, "Workspace unavailable.")
        user = db.get(UserRecord, user_id)
        grant = db.get(Membership, (key, user_id))
        if not grant or not user:
            raise HTTPException(404, "Member no longer available.")
        if user_id == actor or (role_for(user.email, key, grant.role) == "owner" and not admin):
            raise HTTPException(409, "You cannot remove this owner.")
        db.delete(grant)
        db.commit()


def handoff(user_id):
    """The provisioning administrator can leave once another owner has joined."""
    key = current().id
    with users.SessionLocal() as db:
        grants = db.query(Membership).filter_by(workspace_id=key).with_for_update().all()
        own = next((g for g in grants if g.user_id == user_id and g.role == "owner"), None)
        if (key == PRIMARY or own is None or not db.get(Membership, (PRIMARY, user_id))
                or not any(g.user_id != user_id and g.role == "owner" for g in grants)):
            raise HTTPException(409, "A second owner must accept their invitation before handoff.")
        db.delete(own)
        db.commit()
