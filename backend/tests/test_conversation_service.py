import asyncio
import os

from app.db.database import SessionLocal
from app.db.models import Email
from app.services.conversation_service import understand_thread


async def main():
    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]

    with SessionLocal() as db:
        rows = db.query(Email.thread_id).filter(
            Email.thread_id.is_not(None)
        ).order_by(Email.received_at.desc()).all()

    threads = list(dict.fromkeys(row.thread_id for row in rows))
    print("Threads:", len(threads))

    updated = 0

    for thread_id in threads:
        status = await understand_thread(account_id, thread_id)
        print(thread_id, status)

        if status == "updated":
            updated += 1

        if updated == 3:
            break


if __name__ == "__main__":
    asyncio.run(main())