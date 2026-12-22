import asyncio
import os
from app.services.email_parser import parse_email

from app.integrations.zoho.email_service import (
    fetch_email_thread,
    fetch_email_content
)

from app.services.email_parser import clean_email_body, clean_email_header


async def main():

    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]
    thread_id = os.environ["ZOHO_TEST_THREAD_ID"]

    emails = await fetch_email_thread(
        account_id=account_id,
        thread_id=thread_id
    )

    print("Thread ID:", thread_id)
    print("Messages retrieved:", len(emails))

    for email in emails:

        body = await fetch_email_content(
            account_id=account_id,
            message_id=str(email["messageId"]),
            folder_id=str(email["folderId"])
        )

        clean_body = clean_email_body(body)
        parsed = parse_email(body, email.get("subject"))

        print("\n" + "=" * 50)
        print("From:", clean_email_header(email.get("fromAddress")))
        print("To:", clean_email_header(email.get("toAddress")))
        print("Subject:", clean_email_header(email.get("subject")))
        print("Received:", email.get("receivedTime"))
        print("Original characters:", len(clean_body))
        print("Extracted characters:", len(parsed.text))
        print("Inline replies:", parsed.has_inline_replies)
        print("Forwarded:", parsed.is_forwarded)
        print("Needs review:", parsed.needs_review)
        print("Latest message:", parsed.text)


if __name__ == "__main__":
    asyncio.run(main())