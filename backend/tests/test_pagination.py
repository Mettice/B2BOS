import asyncio
import os
from app.integrations.zoho.email_service import fetch_emails, fetch_paginated_emails



async def main():
    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]

    page_one = await fetch_emails(
        account_id, limit=5, start=1
    )

    page_two = await fetch_emails(
        account_id, limit=5, start=6
    )

    print("\nPAGE ONE")
    for email in page_one:
        print(email["messageId"], email.get("subject"))

    print("\nPAGE TWO")
    for email in page_two:
        print(email["messageId"], email.get("subject"))

    ids_one = {email["messageId"] for email in page_one}
    ids_two = {email["messageId"] for email in page_two}

    print("\nDuplicate IDs:", ids_one.intersection(ids_two))

    emails = await fetch_paginated_emails(
        account_id,
        batch_size=5,
        max_emails=15
    )

    for email in emails:
        print(email["messageId"], email.get("subject"))

    ids = [email["messageId"] for email in emails]

    print("Total emails:", len(emails))
    print("Unique emails:", len(set(ids)))

    assert len(emails) <= 15
    assert len(ids) == len(set(ids))


if __name__ == "__main__":
    asyncio.run(main())