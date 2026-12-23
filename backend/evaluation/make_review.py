"""Build a page for checking Claude's facts by hand.

Run from backend/:  python -m evaluation.make_review
"""
import json
import os
import random
import webbrowser
from pathlib import Path

import app.core.config  # noqa: F401  (loads .env)
from app.db.database import SessionLocal
from app.db.models import DealFactRecord, Email
from app.schemas.llm_extraction import FactField
from app.services.message_direction import identify_message_direction


HERE = Path(__file__).parent
DATA = HERE / "data"
SAMPLE_SIZE = 20


def choose_emails(emails: list[Email], size: int) -> list[Email]:
    """Take one email per thread, then a second one, until size is reached.

    The seed is fixed, so the same emails come back on every run.
    """
    picker = random.Random(42)
    threads = {}

    for email in emails:
        threads.setdefault(email.thread_id, []).append(email)

    queues = list(threads.values())

    for queue in queues:
        picker.shuffle(queue)

    picker.shuffle(queues)
    chosen = []

    while len(chosen) < size and any(queues):
        for queue in queues:
            if queue and len(chosen) < size:
                chosen.append(queue.pop())

    return chosen


def main() -> None:
    # The prompt was tuned on this thread, so it would inflate the score.
    tuned_thread = os.getenv("ZOHO_TEST_THREAD_ID")

    with SessionLocal() as db:
        emails = [
            email for email in db.query(Email).filter(
                Email.facts_extracted_at.is_not(None)
            ).order_by(Email.id)
            if email.thread_id != tuned_thread
            and (email.message_text or "").strip()
        ]
        sample = choose_emails(emails, SAMPLE_SIZE)
        review = []

        for email in sample:
            facts = db.query(DealFactRecord).filter_by(
                email_id=email.id
            ).order_by(DealFactRecord.id)

            review.append({
                "message_id": email.message_id,
                "direction": identify_message_direction(
                    email.sender, email.recipient
                )["direction"],
                "subject": email.subject,
                "text": email.message_text,
                "facts": [
                    {
                        "field": fact.field,
                        "product": fact.product,
                        "value": fact.value,
                        "amount": fact.amount,
                        "amount_max": fact.amount_max,
                        "unit": fact.unit,
                        "currency": fact.currency,
                        "quote": fact.quote
                    }
                    for fact in facts
                ]
            })

    payload = json.dumps({
        "fields": [field.value for field in FactField],
        "emails": review
    }, ensure_ascii=False).replace("<", "\\u003c")

    template = (HERE / "review_template.html").read_text(encoding="utf-8")
    DATA.mkdir(exist_ok=True)
    page = DATA / "review.html"
    page.write_text(template.replace("__DATA__", payload), encoding="utf-8")

    print("Emails:", len(review))
    print("Threads:", len({email.thread_id for email in sample}))
    print("Facts to check:", sum(len(email["facts"]) for email in review))
    print("Page:", page)
    webbrowser.open(page.resolve().as_uri())


if __name__ == "__main__":
    main()
