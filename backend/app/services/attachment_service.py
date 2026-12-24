"""Find, download and read the files of the business emails."""
import asyncio
import logging

from fastapi import HTTPException

from app.integrations.zoho.attachment_service import (
    MAX_FILE_SIZE,
    fetch_attachment,
    fetch_attachment_list
)
from app.repositories.attachment_repository import (
    count_failed_attempt,
    get_unchecked_emails,
    save_attachments
)
from app.services.attachment_reader import NEEDS_EYES, read_file
from app.services.scan_reader import read_scan


logger = logging.getLogger(__name__)

MAX_FILES = 10


def _result(file: dict, text="", from_scan=False, problem="") -> dict:
    return {
        "zoho_id": file["attachment_id"],
        "name": file["name"],
        "size": file["size"],
        "text": text,
        "from_scan": from_scan,
        "problem": problem
    }


async def _read_one(email, file: dict) -> dict:
    if file["size"] > MAX_FILE_SIZE:
        return _result(file, problem="It is larger than 10 MB")

    try:
        content = await fetch_attachment(
            email.account_id, email.folder_id, email.message_id,
            file["attachment_id"]
        )
    except HTTPException as exc:
        if exc.status_code == 413:
            return _result(file, problem="It is larger than 10 MB")
        raise

    # In a thread, so a long file does not freeze the page.
    result = await asyncio.to_thread(read_file, file["name"], content)

    if result.status != NEEDS_EYES:
        return _result(file, text=result.text, problem=result.problem)

    text = await read_scan(content, result.media_type)

    if not text:
        return _result(file, problem=(
            "Claude can't open it" if text is None else "No text in it"
        ))

    return _result(file, text=text, from_scan=True)


async def read_new_attachments(account_id: str, thread_id: str) -> None:
    """Each email is looked at once. Emails without files cost nothing."""
    for email in get_unchecked_emails(account_id, thread_id):
        try:
            files = await fetch_attachment_list(
                email.account_id, email.folder_id, email.message_id
            )
            results = [
                await _read_one(email, file) for file in files[:MAX_FILES]
            ]
            results += [
                _result(file, problem="More than 10 files in one email")
                for file in files[MAX_FILES:]
            ]

        except HTTPException:
            # A problem at Zoho: try again at the next sync, three times.
            if count_failed_attempt(email.id):
                logger.error("Gave up on the files of email %s", email.id)
                continue
            raise

        save_attachments(email.id, results)


def files_for_claude(
    message: dict, budget: int
) -> tuple[list[dict], int]:
    """The files of a message, cut to a number of characters in total."""
    files = []

    for file in message.get("attachments", []):
        text = file["text"][:max(budget, 0)]
        budget -= len(text)
        item = {"name": file["name"]}

        if file["problem"]:
            item["not_read"] = file["problem"]
        else:
            item["text"] = text

        if len(text) < len(file["text"]):
            item["shortened"] = True

        if file["from_scan"]:
            item["read_from_picture"] = True

        files.append(item)

    return files, budget


def conversation_for_claude(
    conversation: list[dict], budget: int = 30_000
) -> list[dict]:
    """Emails with their files. The newest files get the space first."""
    result = []

    for message in reversed(conversation):
        item = {
            key: message[key] for key in
            ("direction", "received_at", "subject", "body")
        }
        files, budget = files_for_claude(message, budget)

        if files:
            item["attachments"] = files

        result.append(item)

    return result[::-1]


def text_with_files(message: dict) -> str:
    return "\n".join([
        message["subject"], message["body"] or "",
        *[file["text"] for file in message.get("attachments", [])]
    ])
