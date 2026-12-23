"""Why were facts rejected? Reads the given emails again with Claude.

python -m tests.check_rejected MESSAGE_ID [MESSAGE_ID ...]
"""
import asyncio
import sys

from app.db.database import SessionLocal
from app.db.models import Email
from app.services.conversation_service import load_conversation
from app.services.fact_extractor import extract_facts, quote_is_in


async def main():
    for message_id in sys.argv[1:]:
        with SessionLocal() as db:
            email = db.query(Email).filter_by(message_id=message_id).one()

        conversation = load_conversation(email.account_id, email.thread_id)
        index = [m["message_id"] for m in conversation].index(message_id)
        earlier = conversation[:index]

        _, rejected = await extract_facts(conversation[index], earlier)

        for fact in rejected:
            copied = any(quote_is_in(fact.quote, m["body"]) for m in earlier)
            print(
                "earlier email" if copied else "NOT FOUND",
                f"| {fact.field.value} | {fact.quote!r}"
            )


if __name__ == "__main__":
    asyncio.run(main())
