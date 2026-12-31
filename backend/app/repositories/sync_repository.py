"""Read the small fields needed to skip completed work for one mailbox sync."""
from dataclasses import dataclass, field

from sqlalchemy import func, select

from app.db.database import SessionLocal
from app.db.models import (
    AttachmentCheck, AttachmentRecord, ConversationStateRecord, Email,
    EmailClassificationRecord, ReplyDraftRecord,
)
from app.repositories.mailbox_repository import excluded_folders
from app.services.message_direction import identify_message_direction


@dataclass
class SyncIndex:
    # Scoped to one account and one run. Never cache across requests or workers.
    headers: dict = field(default_factory=dict)
    understood: dict = field(default_factory=dict)
    drafts: dict = field(default_factory=dict)


def read_sync_index(account_id, non_business):
    index = SyncIndex()
    pending = set()
    categories = {}
    draft = ReplyDraftRecord
    state = ConversationStateRecord
    with SessionLocal() as db:
        excluded = {folder for _, folder in excluded_folders(db, account_id)}
        rows = db.query(
            Email.thread_id, Email.folder_id, Email.message_id, Email.sender, Email.recipient,
            Email.received_at, Email.facts_extracted_at.is_not(None).label("has_facts"),
            AttachmentCheck.done, EmailClassificationRecord.category,
        ).outerjoin(AttachmentCheck, AttachmentCheck.email_id == Email.id).outerjoin(
            EmailClassificationRecord, EmailClassificationRecord.email_id == Email.id
        ).filter(Email.account_id == account_id).order_by(Email.received_at, Email.id)
        for row in rows:
            tid = row.thread_id
            messages = index.headers.setdefault(tid, [])
            if row.folder_id in excluded:
                continue
            messages.append(dict(
                message_id=row.message_id, sender=row.sender, recipient=row.recipient,
                received_at=str(row.received_at),
                **identify_message_direction(row.sender, row.recipient),
            ))
            categories[tid] = row.category
            if not row.done or not row.has_facts:
                pending.add(tid)

        understood = dict(db.execute(select(state.thread_id, state.last_message_id)
                                     .where(state.account_id == account_id)).all())
        newest = select(func.max(draft.id)).where(draft.account_id == account_id).group_by(draft.thread_id)
        drafts = {r.thread_id: r for r in db.query(
            draft.thread_id, draft.answers_message_id, draft.status, draft.created_at
        ).filter(draft.id.in_(newest))}
        # A late attachment with readable text can invalidate a waiting reply.
        files = dict(db.execute(select(Email.thread_id, func.max(AttachmentRecord.created_at))
            .join(AttachmentRecord, AttachmentRecord.email_id == Email.id)
            .where(Email.account_id == account_id, Email.folder_id.notin_(excluded),
                   AttachmentRecord.text != "").group_by(Email.thread_id)).all())

    for tid, messages in index.headers.items():
        directions = {m["direction"] for m in messages}
        if "inbound" not in directions:
            index.understood[tid] = "no_customer_message"
        elif "outbound" not in directions and categories[tid] in non_business:
            index.understood[tid] = "not_business"
        elif (tid not in pending and understood.get(tid) == messages[-1]["message_id"]
              and ("outbound" in directions or categories[tid] is not None)):
            index.understood[tid] = "unchanged"

        if not messages or tid in pending:
            continue
        last = messages[-1]
        existing = drafts.get(tid)
        matches = existing and existing.answers_message_id == last["message_id"]
        if last["direction"] != "inbound":
            if not existing or matches:
                index.drafts[tid] = "no_reply_needed"
        elif matches and (existing.status != "waiting" or tid not in files
                          or files[tid] <= existing.created_at):
            index.drafts[tid] = "unchanged"

    return index
