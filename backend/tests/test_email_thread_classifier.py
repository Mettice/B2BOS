import asyncio
import os
import json

from app.services.email_classifier import classify_email
from app.services.email_parser import (
    parse_email,
    clean_email_header
)
from app.integrations.zoho.email_service import (
    fetch_email_thread,
    fetch_email_content
)


async def main():
    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]
    thread_id = os.environ["ZOHO_TEST_THREAD_ID"]
    target_message_id = "1797690633964158500"

    emails = await fetch_email_thread(
        account_id=account_id,
        thread_id=thread_id
    )

    if not emails:
        print("No messages found.")
        return

    emails = sorted(
        emails,
        key=lambda email: int(
            email.get("receivedTime") or 0
        )
    )

    conversation = []
    latest_message = None

    for email in emails:
        message_id = str(email["messageId"])

        body = await fetch_email_content(
            account_id=account_id,
            message_id=message_id,
            folder_id=str(email["folderId"])
        )

        parsed = parse_email(
            body,
            email.get("subject")
        )

        message = {
            "sender": clean_email_header(
                email.get("fromAddress")
            ),
            "recipient": clean_email_header(
                email.get("toAddress")
            ),
            "subject": clean_email_header(
                email.get("subject")
            ),
            "body": parsed.text,
            "needs_review": parsed.needs_review
        }

        if message_id == target_message_id:
            latest_message = message
            break

        conversation.append(message)

    if latest_message is None:
        print("Target message not found.")
        return

    context = json.dumps({
        "previous_messages": conversation,
        "current_message": latest_message
    }, ensure_ascii=False)

    print("Thread ID:", thread_id)
    print("Previous messages:", len(conversation))
    print("Subject:", latest_message["subject"])
    print("Classifying conversation with Claude...")

    result = await classify_email(
        subject=latest_message["subject"],
        body=context
    )

    print("\nClassification result:")
    print(result.model_dump_json(indent=4))


if __name__ == "__main__":
    asyncio.run(main())