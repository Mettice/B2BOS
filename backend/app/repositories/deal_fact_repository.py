from datetime import datetime, timezone

from app.db.database import SessionLocal
from app.db.models import DealFactRecord, Email
from app.schemas.llm_extraction import ExtractedFact


def save_facts(
    account_id: str,
    thread_id: str,
    email_id: int,
    stated_by: str,
    facts: list[ExtractedFact],
    model_used: str
) -> None:
    """Save the facts of one email and mark the email as done.

    Both happen in one transaction, so an email is never marked as done
    without its facts. An email with no facts is marked too, otherwise
    it would be sent to Claude again on every sync.
    """
    with SessionLocal() as db:
        db.query(DealFactRecord).filter_by(email_id=email_id).delete()

        for fact in facts:
            db.add(DealFactRecord(
                account_id=account_id,
                thread_id=thread_id,
                email_id=email_id,
                stated_by=stated_by,
                model_used=model_used,
                **fact.model_dump(mode="json")
            ))

        db.query(Email).filter_by(id=email_id).update({
            "facts_extracted_at":
                datetime.now(timezone.utc).replace(tzinfo=None)
        })

        db.commit()


def get_facts(account_id: str, thread_id: str) -> list[DealFactRecord]:
    """Return the facts of a thread, oldest email first."""
    with SessionLocal() as db:
        return db.query(DealFactRecord).join(
            Email, Email.id == DealFactRecord.email_id
        ).filter(
            DealFactRecord.account_id == account_id,
            DealFactRecord.thread_id == thread_id
        ).order_by(Email.received_at, DealFactRecord.id).all()


def get_facts_with_dates(account_id: str, thread_id: str) -> list[dict]:
    """Facts for the page, oldest email first, with the date of the email."""
    with SessionLocal() as db:
        rows = db.query(DealFactRecord, Email.received_at).join(
            Email, Email.id == DealFactRecord.email_id
        ).filter(
            DealFactRecord.account_id == account_id,
            DealFactRecord.thread_id == thread_id
        ).order_by(Email.received_at, DealFactRecord.id).all()

    return [
        {
            "email_id": fact.email_id,
            "field": fact.field,
            "product": fact.product,
            "value": fact.value,
            "amount": fact.amount,
            "unit": fact.unit,
            "stated_by": fact.stated_by,
            "quote": fact.quote,
            "received_at": str(received_at)
        }
        for fact, received_at in rows
    ]
