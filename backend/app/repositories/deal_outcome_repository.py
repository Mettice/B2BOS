from datetime import datetime, timezone

from app.db.database import SessionLocal
from app.db.models import DealOutcomeRecord


def get_outcomes() -> dict[tuple[str, str], str]:
    with SessionLocal() as db:
        return {
            (row.account_id, row.thread_id): row.outcome
            for row in db.query(DealOutcomeRecord)
        }


def set_outcome(
    account_id: str, thread_id: str, outcome: str | None
) -> None:
    """Won or lost. None puts the deal back where the emails say it is."""
    with SessionLocal() as db:
        db.query(DealOutcomeRecord).filter_by(
            account_id=account_id, thread_id=thread_id
        ).delete()

        if outcome:
            db.add(DealOutcomeRecord(
                account_id=account_id, thread_id=thread_id, outcome=outcome,
                decided_at=datetime.now(timezone.utc).replace(tzinfo=None)
            ))

        db.commit()
