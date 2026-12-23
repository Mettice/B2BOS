import asyncio
import os

from app.services.conversation_service import load_conversation
from app.services.fact_extractor import extract_facts


async def main():
    conversation = load_conversation(
        os.environ["ZOHO_TEST_ACCOUNT_ID"],
        os.environ["ZOHO_TEST_THREAD_ID"]
    )

    for index, message in enumerate(conversation):
        accepted, rejected = await extract_facts(
            message, conversation[:index]
        )
        print(
            f"\nEmail {index + 1} ({message['direction']}):"
            f" {len(accepted)} facts, {len(rejected)} rejected"
        )

        for fact in accepted:
            print(f"  {fact.field.value} | {fact.product} | {fact.value}")

        for fact in rejected:
            print(f"  REJECTED {fact.field.value} | \"{fact.quote}\"")


if __name__ == "__main__":
    asyncio.run(main())