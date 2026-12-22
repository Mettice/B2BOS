from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import Email
from app.repositories.conversation_repository import (
    get_conversation_state,
    save_conversation_state
)
from app.services.email_extractor import extract_email_requirements
from app.services.message_direction import identify_message_direction


def load_conversation(account_id: str, thread_id: str) -> list[dict]:
    """Return the saved messages of a thread, oldest first."""
    with SessionLocal() as db:
        emails = db.query(Email).filter(
            Email.account_id == account_id,
            Email.thread_id == thread_id
        ).order_by(Email.received_at, Email.id).all()

    return [
        {
            "message_id": email.message_id,
            "sender": email.sender,
            "recipient": email.recipient,
            "subject": email.subject,
            "body": email.message_text,
            "received_at": str(email.received_at),
            "needs_review": bool(email.needs_review),
            **identify_message_direction(email.sender, email.recipient)
        }
        for email in emails
    ]


async def understand_thread(account_id: str, thread_id: str) -> str:
    """Update the saved understanding of a thread if it has new messages."""
    conversation = load_conversation(account_id, thread_id)

    # Nobody outside the company has written, so there is no deal to follow.
    if not any(m["direction"] == "inbound" for m in conversation):
        return "no_customer_message"

    latest = conversation[-1]
    record = get_conversation_state(account_id, thread_id)

    # Checked before calling Claude, so an unchanged thread costs nothing.
    if record and record.last_message_id == latest["message_id"]:
        return "unchanged"

    state = await extract_email_requirements(
        current_message=latest,
        previous_messages=conversation[:-1]
    )

    save_conversation_state(
        account_id=account_id,
        thread_id=thread_id,
        last_message_id=latest["message_id"],
        state=state,
        model_used=settings.ANTHROPIC_MODEL
    )

    return "updated"