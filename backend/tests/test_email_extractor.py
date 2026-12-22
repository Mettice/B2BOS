import asyncio
import os

from app.services.message_direction import (
    identify_message_direction
)
from app.services.email_extractor import (
    extract_email_requirements
)
from app.services.email_parser import (
    parse_email,
    clean_email_header
)
from app.integrations.zoho.email_service import (
    fetch_emails,
    fetch_email_thread,
    fetch_email_content
)

from app.core.config import settings

from app.repositories.conversation_repository import (
    get_conversation_state,
    save_conversation_state
)

from app.schemas.conversation import ConversationUnderstanding


async def process_thread(account_id: str, thread_id: str):

    emails = await fetch_email_thread(
        account_id=account_id,
        thread_id=thread_id
    )

    if not emails:
        print("No messages found.")
        return False

    emails = sorted(
        emails,
        key=lambda email: int(
            email.get("receivedTime") or 0
        )
    )

    conversation = []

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

        sender = clean_email_header(
            email.get("fromAddress")
        )

        recipient = clean_email_header(
            email.get("toAddress")
        )

        direction = identify_message_direction(
            sender=sender,
            recipient=recipient
        )

        conversation.append({
            "message_id": message_id,
            "sender": sender,
            "sender_name": clean_email_header(
                email.get("sender")
            ) or None,
            "sender_email": sender,
            "recipient": recipient,
            "subject": clean_email_header(
                email.get("subject")
            ),
            "body": parsed.text,
            "received_at": email.get("receivedTime"),
            "needs_review": parsed.needs_review,
            **direction
        })

        print(
            "Message:", message_id,
            "| Direction:", direction["direction"],
            "| Role:", direction["sender_role"]
        )

    previous_messages = conversation[:-1]
    current_message = conversation[-1]

    print("\nThread ID:", thread_id)
    print("Total messages:", len(conversation))
    print("Previous messages:", len(previous_messages))
    print("Current message ID:", current_message["message_id"])
    print("Current direction:", current_message["direction"])
    print("Subject:", current_message["subject"])

    print("\nUnderstanding conversation with Claude...")

    result = await extract_email_requirements(
        current_message=current_message,
        previous_messages=previous_messages
    )

    print("\nConversation understanding:")
    print(result.model_dump_json(indent=4))

    # Save conversation state

    saved = save_conversation_state(
        account_id=account_id,
        thread_id=thread_id,
        last_message_id=current_message["message_id"],
        state=result,
        model_used=settings.ANTHROPIC_MODEL
    )

    if saved:
        print("\nConversation state saved successfully.")
    else:
        print("\nConversation state already exists for this message.")

    # Retrieve conversation state

    record = get_conversation_state(
        account_id=account_id,
        thread_id=thread_id
    )

    if record is None:
        raise RuntimeError("Conversation state was not found.")

    # Reconstruct the Pydantic object

    restored_state = ConversationUnderstanding.model_validate(
        record.state
    )

    print("\nStored conversation details:")
    print("Thread ID:", record.thread_id)
    print("Last message ID:", record.last_message_id)
    print("Version:", record.version)
    print("Model used:", record.model_used)
    print("Updated at:", record.updated_at)
    print("Current stage:", restored_state.current_stage)
    print("Requires response:", restored_state.requires_response)

    assert record.last_message_id == current_message["message_id"]

    if saved:
        assert restored_state == result

    print("\nPersistence verification passed.")

    return True


async def main():

    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]

    recent_emails = await fetch_emails(
        account_id=account_id,
        limit=50
    )

    thread_ids = []

    for email in recent_emails:

        thread_id = email.get("threadId")

        if thread_id is None:
            continue

        thread_id = str(thread_id)

        if thread_id not in thread_ids:
            thread_ids.append(thread_id)

        if len(thread_ids) == 5:
            break

    if not thread_ids:
        print("No conversation threads found.")
        return

    print("Unique conversations found:", len(thread_ids))

    successful = 0
    failed = 0

    for index, thread_id in enumerate(thread_ids, start=1):

        print("\n" + "=" * 70)
        print(f"CONVERSATION {index} OF {len(thread_ids)}")
        print("=" * 70)

        try:
            completed = await process_thread(
                account_id=account_id,
                thread_id=thread_id
            )

            if completed:
                successful += 1
            else:
                failed += 1

        except Exception as error:
            failed += 1
            print("Thread failed:", thread_id)
            print("Error:", str(error))

    print("\n" + "=" * 70)
    print("TEST SUMMARY")
    print("=" * 70)

    print("Conversations tested:", len(thread_ids))
    print("Successful:", successful)
    print("Failed:", failed)


if __name__ == "__main__":
    asyncio.run(main())