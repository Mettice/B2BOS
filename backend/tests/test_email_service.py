
import asyncio
import os
from app.integrations.zoho.email_service import fetch_emails, fetch_email_content
from app.services.email_parser import clean_email_body
from app.repositories.email_repository import save_email
from app.schemas.email import IncomingEmail


async def main():
    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]

    emails = await fetch_emails(account_id, limit = 2)
    for email in emails:
        print("Subject:", email.get("subject"))
        print("Message ID:", email.get("messageId"))
        print("Thread ID:", email.get("threadId"))
        print("Thread count:", email.get("threadCount"))
        print("Received time:", email.get("receivedTime"))
        print()

    print(f"Emails retrieved: {len(emails)}")

    for email in emails:
        message_id = str(email["messageId"])
        folder_id = str(email["folderId"])

        body = await fetch_email_content(
            account_id=account_id,
            message_id=message_id,
            folder_id=folder_id
        )

        clean_body = clean_email_body(body)

        validated_email = IncomingEmail(
            account_id=account_id,
            message_id=message_id,
            folder_id=folder_id,
            sender=email["fromAddress"],
            subject=email.get("subject") or "",
            body=clean_body
        )

        saved = save_email(validated_email)

        if saved:
            print("Email saved successfully")
        else:
            print("Email already exists. Skipping.")

        print("Subject:", validated_email.subject)


if __name__ == "__main__":
    asyncio.run(main())