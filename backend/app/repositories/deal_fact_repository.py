from app.db.database import SessionLocal
from app.db.models import DealFactRecord
from app.schemas.llm_extraction import ExtractedFact


def replace_facts(
    account_id: str,
    thread_id: str,
    facts: list[ExtractedFact],
    sources: dict[str, dict],
    model_used: str
) -> int:
    """Save the facts of a thread in place of the previous ones.

    sources maps a message ID to its email_id and stated_by.
    The delete and the inserts are one transaction, so an error
    halfway through leaves the old facts untouched.
    """
    with SessionLocal() as db:
        db.query(DealFactRecord).filter_by(
            account_id=account_id,
            thread_id=thread_id
        ).delete()

        for fact in facts:
            source = sources[fact.message_id]

            db.add(DealFactRecord(
                account_id=account_id,
                thread_id=thread_id,
                email_id=source["email_id"],
                stated_by=source["stated_by"],
                model_used=model_used,
                **fact.model_dump(mode="json", exclude={"message_id"})
            ))

        db.commit()

    return len(facts)


def get_facts(account_id: str, thread_id: str) -> list[DealFactRecord]:
    with SessionLocal() as db:
        return db.query(DealFactRecord).filter_by(
            account_id=account_id,
            thread_id=thread_id
        ).order_by(DealFactRecord.id).all()