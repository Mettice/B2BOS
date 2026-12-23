import asyncio

from app.services.sync_scheduler import sync_all_accounts


async def main():
    for result in (await sync_all_accounts()).values():
        print(result)


if __name__ == "__main__":
    asyncio.run(main())