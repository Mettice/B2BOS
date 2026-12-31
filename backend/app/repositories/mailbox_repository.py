"""Folder metadata queries that never transfer the saved message lists."""
from sqlalchemy import JSON, column, func, select

from app.db.models import MailboxSnapshot


def excluded_folders(db, account_id=None, *, include_sent=False):
    """Return only (account, folder ID) pairs, including for legacy snapshots."""
    unpack = (
        func.json_each if db.get_bind().dialect.name == "sqlite"
        else func.json_array_elements
    )
    folders = unpack(MailboxSnapshot.folders).table_valued(
        column("value", JSON), joins_implicitly=True
    )
    folder = folders.c.value
    kind = func.coalesce(
        folder["provider_type"].as_string(), folder["type"].as_string()
    )
    excluded = ["drafts", "trash", "spam", "templates", "outbox"]
    if include_sent:
        excluded.append("sent")
    stmt = (
        select(MailboxSnapshot.account_id, folder["id"].as_string())
        .select_from(MailboxSnapshot, folders)
        .where(kind.in_(excluded), folder["id"].as_string().is_not(None))
    )
    if account_id is not None:
        stmt = stmt.where(MailboxSnapshot.account_id == account_id)
    return {(account, str(fid)) for account, fid in db.execute(stmt)}
