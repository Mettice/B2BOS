from app.core.workspace import runtime
import logging
from collections import Counter

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import Email
from app.repositories.mailbox_repository import excluded_folders
from app.repositories.sync_repository import read_sync_index
from app.repositories.conversation_repository import (
    get_conversation_state,
    save_conversation_state
)
from app.repositories.classification_repository import (
    get_classification,
    save_classification
)
from app.schemas.classification import EmailCategory
from app.repositories.attachment_repository import (
    get_thread_attachments
)
from app.services.attachment_service import read_new_attachments
from app.services.email_classifier import classify_email
from app.services.email_extractor import extract_email_requirements
from app.services.message_direction import identify_message_direction
from app.repositories.deal_fact_repository import save_facts
from app.services.fact_extractor import extract_facts

logger = logging.getLogger(__name__)

NOT_BUSINESS = {EmailCategory.SPAM, EmailCategory.NEWSLETTER}

def _messages(account_id, thread_id, *, headers_only=False, latest_only=False):
    fields = [Email.id, Email.message_id, Email.sender, Email.recipient,
              Email.subject, Email.received_at]
    if not headers_only:
        fields.extend([Email.message_text, Email.needs_review, Email.facts_extracted_at])
    with SessionLocal() as db:
        excluded = [fid for _, fid in excluded_folders(db, account_id)]
        query = db.query(*fields).filter(
            Email.account_id == account_id,
            Email.thread_id == thread_id,
            Email.folder_id.notin_(excluded)
        )
        if latest_only:
            emails = query.order_by(Email.received_at.desc(), Email.id.desc()).limit(1).all()
        else:
            emails = query.order_by(Email.received_at, Email.id).all()

    files = {} if headers_only else get_thread_attachments(account_id, thread_id)

    return [
        {
            "email_id": email.id,
            "message_id": email.message_id,
            "sender": email.sender,
            "recipient": email.recipient,
            "subject": email.subject,
            "received_at": str(email.received_at),
            **identify_message_direction(email.sender, email.recipient),
            **({} if headers_only else {
                "body": email.message_text,
                "needs_review": bool(email.needs_review),
                "facts_extracted": email.facts_extracted_at is not None,
                "attachments": files.get(email.id, [])
            })
        }
        for email in emails
    ]


def load_conversation(account_id: str, thread_id: str) -> list[dict]:
    """Return the saved messages of a thread, oldest first."""
    return _messages(account_id, thread_id)


def load_thread_headers(account_id: str, thread_id: str, *, latest_only=False) -> list[dict]:
    """For status and list views that never display message or attachment text."""
    return _messages(account_id, thread_id, headers_only=True, latest_only=latest_only)


async def is_business(conversation: list[dict]) -> bool:
    """Filter out newsletters and spam before the expensive step."""
    # The company answered, so it is a real conversation.
    if any(m["direction"] == "outbound" for m in conversation):
        return True

    latest = conversation[-1]
    result = get_classification(latest["email_id"])

    if result is None:
        result = await classify_email(latest["subject"], latest["body"])
        save_classification(
            latest["email_id"], result, settings.ANTHROPIC_MODEL
        )

    return result.category not in NOT_BUSINESS

async def save_new_facts(
    account_id: str,
    thread_id: str,
    conversation: list[dict]
) -> None:
    """Extract the facts of each email once, the first time it is seen."""
    for index, message in enumerate(conversation):
        if message["facts_extracted"]:
            continue

        accepted, rejected = await extract_facts(
            message, conversation[:index]
        )

        if rejected:
            logger.warning(
                "%s facts rejected for message %s: quote not in the email",
                len(rejected),
                message["message_id"]
            )

        save_facts(
            account_id=account_id,
            thread_id=thread_id,
            email_id=message["email_id"],
            stated_by=(
                "company" if message["direction"] == "outbound"
                else "customer"
            ),
            facts=accepted,
            model_used=settings.ANTHROPIC_MODEL
        )

async def understand_thread(account_id: str, thread_id: str) -> str:
    """Update the saved understanding of a thread if it has new messages."""
    conversation = load_conversation(account_id, thread_id)

    # Nobody outside the company has written, so there is no deal to follow.
    if not any(m["direction"] == "inbound" for m in conversation):
        return "no_customer_message"

    if not await is_business(conversation):
        return "not_business"

    await read_new_attachments(account_id, thread_id)
    conversation = load_conversation(account_id, thread_id)

    await save_new_facts(account_id, thread_id, conversation)

    latest = conversation[-1]
    record = get_conversation_state(account_id, thread_id)

    # Checked before calling Claude, so an unchanged thread costs nothing.
    if record and record.last_message_id == latest["message_id"]:
        return "unchanged"

    # The files are left out here: they only matter for facts and drafts.
    emails = [
        {key: m[key] for key in m if key != "attachments"}
        for m in conversation
    ]
    state = await extract_email_requirements(
        current_message=emails[-1],
        previous_messages=emails[:-1]
    )

    save_conversation_state(
        account_id=account_id,
        thread_id=thread_id,
        last_message_id=latest["message_id"],
        state=state,
        model_used=settings.ANTHROPIC_MODEL
    )

    return "updated"

async def understand_all_threads(account_id: str, index=None) -> dict:
    """Go through every thread. Only threads with new messages cost money."""
    async with runtime().threads:
        if index is None:
            index = read_sync_index(account_id, NOT_BUSINESS)

        summary = Counter()

        for thread_id in index.headers:
            try:
                result = index.understood.get(thread_id)
                if result is None:
                    result = await understand_thread(account_id, thread_id)
                summary[result] += 1

            except Exception as exc:
                # The thread stays unprocessed, so the next sync retries it.
                summary["failed"] += 1
                logger.error(
                    "Understanding failed for thread %s: %s",
                    thread_id,
                    type(exc).__name__
                )

        return dict(summary)
