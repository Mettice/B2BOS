import asyncio
import os

from app.integrations.zoho.token_manager import get_valid_access_token


async def main():
    account_id = os.environ["ZOHO_TEST_ACCOUNT_ID"]

    token = await get_valid_access_token(account_id)

    assert token, "No access token returned"

    print("Access token retrieved successfully")


if __name__ == "__main__":
    asyncio.run(main())