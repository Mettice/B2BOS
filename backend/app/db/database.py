from uuid import uuid4
from functools import lru_cache
import re
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker, DeclarativeBase, Session
from sqlalchemy.schema import CreateSchema
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.workspace import PRIMARY, current, runtime


def database_url(value):
    url = make_url(value)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    return url


# Check idle connections before reuse after Neon scales to zero.
engine = create_engine(database_url(settings.DATABASE_URL), pool_pre_ping=True)
DirectorySession = sessionmaker(bind=engine)


def _schema(key):
    if not re.fullmatch(r"[a-f0-9]{32}", key):
        raise ValueError("Invalid workspace identifier")
    return "company_" + key


@lru_cache(maxsize=None)
def company_engine(root, key):
    if key == PRIMARY:
        return root
    schema = _schema(key)
    if root.dialect.name == "postgresql":
        # Qualify every ORM and Core table, including joins, bulk updates and deletes.
        # No connection-level search_path state to leak through a pooled connection.
        return root.execution_options(schema_translate_map={None: schema})
    if root.dialect.name != "sqlite":
        raise ValueError("Unsupported database")
    if root.url.database in (None, "", ":memory:"):
        return create_engine("sqlite://", poolclass=StaticPool,
                             connect_args={"check_same_thread": False})
    file = Path(root.url.database)
    # Keep a .db extension so SQLite files and journals remain covered by .gitignore.
    path = file.with_name(f"{file.name}.{schema}.db")
    return create_engine(root.url.set(database=str(path)))


def workspace_engine():
    return company_engine(engine, current().id)


def prepare_company(root, key, *, transaction=None, mailbox=None):
    """Create only data tables. Identity and company membership live in the directory."""
    from app.db.models import UserRecord, WorkspaceRecord, Membership, Invitation, MailboxOwner, SignupTicket, ZohoToken
    directory = {m.__table__ for m in (
        UserRecord, WorkspaceRecord, Membership, Invitation, MailboxOwner, SignupTicket
    )}
    tables = [t for t in Base.metadata.sorted_tables if t not in directory]
    target = company_engine(root, key)
    if transaction is not None and root.dialect.name == "postgresql":
        # Use the directory transaction for schema provisioning and the first grant.
        transaction.execute(CreateSchema(_schema(key)))
        conn = transaction.connection()
        try:
            conn.execution_options(schema_translate_map={None: _schema(key)})
            Base.metadata.create_all(conn, tables=tables, checkfirst=False)
            if mailbox:
                conn.execute(ZohoToken.__table__.insert(), mailbox)
        finally:
            conn.execution_options(schema_translate_map=None)
        return
    with target.begin() as conn:
        Base.metadata.create_all(conn, tables=tables)
        if mailbox:
            conn.execute(ZohoToken.__table__.insert(), mailbox)


class WorkspaceSession(Session):
    def __init__(self, *, bind=None, **kwargs):
        super().__init__(bind=workspace_engine() if bind is None else bind, **kwargs)


SessionLocal = sessionmaker(class_=WorkspaceSession)


@event.listens_for(SessionLocal, "after_commit")
def _record_change(session):
    runtime().revision = uuid4().hex


def review_revision():
    return runtime().revision


class Base(DeclarativeBase):
    pass
