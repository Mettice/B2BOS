import asyncio
from app.services.classification_pipeline import process_unclassified_emails


async def main():

    result = await process_unclassified_emails(limit=5)

    print("Classification pipeline completed")
    print("Retrieved:", result["retrieved"])
    print("Classified:", result["classified"])
    print("Skipped:", result["skipped"])
    print("Failed:", result["failed"])
    print("Requires response:", result["requires_response"])


if __name__ == "__main__":
    asyncio.run(main())