import os
from email.utils import getaddresses


def get_company_addresses():
    return {
        address.strip().lower()
        for address in os.getenv(
            "COMPANY_EMAIL_ADDRESSES", ""
        ).split(",")
        if address.strip()
    }


def check_company_addresses() -> None:
    """Stop the app from starting with a missing or unfinished address.

    With a wrong address every email looks like it comes from a stranger,
    so no customer would ever show up as waiting.
    """
    addresses = get_company_addresses()

    if not addresses or any("@" not in address for address in addresses):
        raise RuntimeError(
            "COMPANY_EMAIL_ADDRESSES in .env must be the mailbox address, "
            f"such as sales@example.com. It is now: {sorted(addresses)}"
        )


def identify_message_direction(
    sender: str,
    recipient: str
) -> dict:

    company_addresses = get_company_addresses()

    senders = {
        address.lower()
        for _, address in getaddresses([sender or ""])
        if address
    }

    recipients = {
        address.lower()
        for _, address in getaddresses([recipient or ""])
        if address
    }

    if not company_addresses:
        raise ValueError(
            "Company email addresses are not configured"
        )

    sender_is_company = bool(
        senders & company_addresses
    )

    recipient_is_company = bool(
        recipients & company_addresses
    )

    if sender_is_company:
        if recipients and recipients <= company_addresses:
            return {
                "direction": "internal",
                "sender_role": "company"
            }

        if recipients - company_addresses:
            return {
                "direction": "outbound",
                "sender_role": "supplier"
            }

    elif senders and recipient_is_company:
        return {
            "direction": "inbound",
            "sender_role": "external"
        }

    return {
        "direction": "unknown",
        "sender_role": "unknown"
    }