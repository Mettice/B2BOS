import asyncio
import os
from app.services.email_ingestion import ingest_emails


async def main():
    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]

    result = await ingest_emails(
        account_id=account_id,
        limit=20,
        batch_size=10
    )

    print("Email ingestion completed")
    print("Retrieved:", result["retrieved"])
    print("Saved:", result["saved"])
    print("Skipped:", result["skipped"])
    print("Failed:", result["failed"])


if __name__ == "__main__":
    asyncio.run(main())