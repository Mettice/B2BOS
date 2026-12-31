"""The approval page and the data behind it."""
import logging
import re
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from app.api.auth import scoped_page
from app.core.workspace import current
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.core.config import settings
from app.db.database import review_revision
from app.integrations.zoho.attachment_service import fetch_attachment
from app.repositories.attachment_repository import get_attachment
from app.repositories.catalog_repository import get_catalog_info
from app.repositories.deal_fact_repository import get_facts_with_dates
from app.repositories.draft_repository import (
    count_work,
    finish_draft,
    get_waiting_draft,
    list_business_threads,
    list_handled_drafts,
    list_other_threads,
    list_waiting_drafts,
    reopen_draft
)
from app.services.catalog_service import build_matcher, find_gaps
from app.services.chat_service import ask_assistant
from app.services.conversation_service import load_conversation, load_thread_headers
from app.services.deal_summary import build_deal_note
from app.services.draft_service import explain_problem, get_status
from app.services.fact_extractor import quote_is_in
from app.services.follow_up_service import other_side
from app.services.message_direction import get_company_addresses
from app.services.sync_scheduler import get_sync_status, connected_accounts, sync_progress
from app.services.mailbox_folders import get_mailbox_snapshots, get_folder_message, refresh_mailbox_folders
from app.integrations.zoho.email_service import fetch_email_content
from app.services.email_parser import clean_email_body


logger = logging.getLogger(__name__)

STATIC = Path(__file__).parent.parent / "static"
PAGE = STATIC / "inbox.html"
FONTS = {file.name: file for file in (STATIC / "fonts").glob("*.woff2")}
BLANK = re.compile(r"\[[^\[\]]+\]")

TYPE_ORDER = {"buyer": 0, "other": 1, "supplier": 2}
URGENCY_ORDER = {"high": 0, "normal": 1, "low": 2}


# The login in app/api/auth.py protects every address here.
router = APIRouter()


class SentReply(BaseModel):
    text: str


class Dismissal(BaseModel):
    # A JSON body stops other websites from posting to this address.
    dismiss: bool


class Reopening(BaseModel):
    reopen: bool


class MailboxRefresh(BaseModel):
    refresh: bool


class ChatTurn(BaseModel):
    role: Literal["person", "assistant"]
    text: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    # The reply as it is on the page, with the blanks already filled in.
    reply: str = Field(max_length=20000)
    history: list[ChatTurn] = Field(default=[], max_length=12)


def _messages_for_page(conversation: list[dict]) -> list[dict]:
    return [
        {
            **{
                key: message[key] for key in
                ("email_id", "direction", "sender", "received_at", "body")
            },
            "attachments": [
                {
                    key: file[key] for key in
                    ("id", "name", "size", "from_scan", "problem")
                }
                for file in message.get("attachments", [])
            ]
        }
        for message in conversation
    ]


def _add_file_of_facts(facts: list[dict], conversation: list[dict]) -> None:
    """Find out which facts come from a file instead of the email itself."""
    emails = {
        message["email_id"]: message for message in conversation
        if message.get("attachments")
    }

    for fact in facts:
        email = emails.get(fact["email_id"])

        if email and not quote_is_in(fact["quote"], email["body"]):
            fact["attachment_id"] = next(
                (
                    file["id"] for file in email["attachments"]
                    if quote_is_in(fact["quote"], file["text"])
                ),
                None
            )


@router.get("/inbox")
def inbox_page(request: Request):
    return scoped_page(PAGE, request)


@router.get("/inbox/fonts/{name}")
def font(name: str):
    if name not in FONTS:
        raise HTTPException(status_code=404)

    return FileResponse(FONTS[name], media_type="font/woff2")


@router.get("/api/drafts")
def get_drafts() -> list[dict]:
    result = []
    matcher = build_matcher()

    for draft in list_waiting_drafts():
        conversation = load_conversation(draft.account_id, draft.thread_id)
        latest = conversation[-1]
        facts = get_facts_with_dates(draft.account_id, draft.thread_id)
        _add_file_of_facts(facts, conversation)

        result.append({
            "id": draft.id,
            "account_id": draft.account_id,
            "thread_id": draft.thread_id,
            "contact": other_side(conversation),
            # A reminder follows our own last email, a reply follows theirs.
            "follow_up": latest["direction"] == "outbound",
            "recipient": latest["recipient"],
            "subject": latest["subject"],
            "waiting_since": latest["received_at"],
            "contact_type": draft.contact_type,
            "urgency": draft.urgency,
            "urgency_reason": draft.urgency_reason,
            "customer_wants": draft.customer_wants,
            "missing_information": draft.missing_information,
            "points_to_check": draft.points_to_check,
            "warnings": draft.warnings,
            "draft": draft.draft,
            "written_at": str(draft.created_at),
            "fact_count": len(facts),
            "deal_note": build_deal_note(facts),
            # Looked up each time, so an added product counts at once.
            "not_in_catalog": (
                [] if draft.contact_type == "supplier"
                else find_gaps(facts, matcher)
            ),
            "conversation": _messages_for_page(conversation)
        })

    return sorted(result, key=lambda item: (
        TYPE_ORDER.get(item["contact_type"], 1),
        URGENCY_ORDER.get(item["urgency"], 1),
        item["waiting_since"]
    ))


@router.get("/api/conversations")
def get_conversations() -> list[dict]:
    """Every business conversation, the most recent first."""
    result = []

    for account_id, thread_id in list_business_threads():
        conversation = load_conversation(account_id, thread_id)

        if not conversation:
            continue

        latest = conversation[-1]
        other_side = next(
            (m["sender"] for m in conversation if m["direction"] == "inbound"),
            latest["recipient"] or latest["sender"]
        )

        result.append({
            "thread_id": thread_id,
            "contact": other_side,
            "subject": latest["subject"],
            "last_at": latest["received_at"],
            "we_wrote_last": latest["direction"] == "outbound",
            "conversation": _messages_for_page(conversation)
        })

    return sorted(result, key=lambda item: item["last_at"], reverse=True)


@router.get("/api/other")
def get_other_threads() -> list[dict]:
    """Newsletters, notifications and other mail that is not a deal."""
    ours = get_company_addresses()

    return [
        {
            "account_id": thread["account_id"],
            "thread_id": thread["thread_id"],
            "contact": (
                thread["recipient"] or thread["sender"]
                if (thread["sender"] or "").lower() in ours
                else thread["sender"]
            ),
            "subject": thread["subject"],
            "last_at": thread["last_at"]
        }
        for thread in list_other_threads()
    ]


@router.get("/api/mailbox")
def mailbox_folders():
    return get_mailbox_snapshots()


@router.post("/api/mailbox/refresh")
async def refresh_folders(body: MailboxRefresh):
    """Read-only provider refresh: no ingestion, classification or drafting."""
    if not body.refresh:
        raise HTTPException(400, "Confirm the folder refresh.")
    for account_id in connected_accounts():
        await refresh_mailbox_folders(account_id)
    return get_mailbox_snapshots()


@router.get("/api/mailbox/{account_id}/{folder_id}/{message_id}")
async def mailbox_message(account_id: str, folder_id: str, message_id: str):
    message = get_folder_message(account_id, folder_id, message_id)
    if message is None:
        raise HTTPException(404, "Refresh folders to find this message.")
    content = await fetch_email_content(account_id, message_id, folder_id)
    return {**message, "body": clean_email_body(content)}


@router.get("/api/threads/{account_id}/{thread_id}")
def get_thread(account_id: str, thread_id: str) -> list[dict]:
    """The emails of one conversation, to read only."""
    conversation = load_conversation(account_id, thread_id)

    if not conversation:
        raise HTTPException(
            status_code=404, detail="There is nothing to show for this email"
        )

    return _messages_for_page(conversation)


def _file_or_404(attachment_id: int) -> dict:
    file = get_attachment(attachment_id)

    if file is None:
        raise HTTPException(status_code=404, detail="There is no such file")

    return file


@router.get("/api/attachments/{attachment_id}/text")
def get_attachment_text(attachment_id: int) -> dict:
    return {"text": _file_or_404(attachment_id)["text"]}


@router.get("/api/attachments/{attachment_id}/file")
async def download_attachment(attachment_id: int) -> Response:
    """Fetched from the mailbox each time, so no files are stored here."""
    file = _file_or_404(attachment_id)
    content = await fetch_attachment(
        file["account_id"], file["folder_id"], file["message_id"],
        file["zoho_id"]
    )

    # Always a download: a file from a stranger must not open as a page.
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition":
                f"attachment; filename*=UTF-8''{quote(file['name'], safe='')}"
        }
    )


@router.get("/api/review-version")
def review_version() -> dict:
    """A small, authenticated poll. A running sync can change even without writes."""
    return {"revision": review_revision(), **sync_progress()}


@router.get("/api/status")
def status() -> dict:
    return {
        **get_status(),
        **get_sync_status(),
        "app_name": settings.APP_NAME,
        "company_name": current().name,
        "work": count_work(),
        "has_catalog": get_catalog_info() is not None
    }


def used_as_written(draft: str, final_reply: str) -> bool:
    """True when the person only filled in the blanks."""
    parts = [re.escape(part) for part in BLANK.split(draft.strip())]

    return re.fullmatch(
        ".+?".join(parts), final_reply.strip(), re.DOTALL
    ) is not None


@router.get("/api/handled")
def get_handled() -> list[dict]:
    result = []

    for draft in list_handled_drafts():
        conversation = load_thread_headers(draft.account_id, draft.thread_id)
        if not conversation:
            continue
        question = next(
            (
                message for message in conversation
                if message["message_id"] == draft.answers_message_id
            ),
            conversation[-1]
        )

        result.append({
            "id": draft.id,
            "contact": other_side(conversation),
            "follow_up": question["direction"] == "outbound",
            "subject": question["subject"],
            "status": draft.status,
            "handled_at": str(draft.handled_at),
            "final_reply": draft.final_reply,
            "as_written": bool(draft.final_reply) and used_as_written(
                draft.draft, draft.final_reply
            )
        })

    return result


@router.post("/api/drafts/{draft_id}/chat")
async def chat(draft_id: int, body: ChatRequest) -> dict:
    """Answer a question or change the reply. The page keeps the result."""
    draft = get_waiting_draft(draft_id)

    if draft is None:
        raise HTTPException(
            status_code=409,
            detail="This draft changed. Reload to see the latest version."
        )

    try:
        return await ask_assistant(
            conversation=load_conversation(draft.account_id, draft.thread_id),
            reply=body.reply,
            noticed=[*draft.warnings, *draft.points_to_check],
            history=[turn.model_dump() for turn in body.history],
            request=body.message,
            facts=get_facts_with_dates(draft.account_id, draft.thread_id)
        )

    except Exception as exc:
        problem = explain_problem(exc)
        logger.error("Chat failed for draft %s: %s", draft_id, problem)
        raise HTTPException(
            status_code=502,
            detail=f"The assistant couldn't answer. {problem}"
        )


@router.post("/api/drafts/{draft_id}/sent")
def mark_as_sent(draft_id: int, reply: SentReply) -> dict:
    if not reply.text.strip():
        raise HTTPException(status_code=400, detail="The reply is empty")

    # Checked here too, not only on the page.
    if BLANK.search(reply.text):
        raise HTTPException(
            status_code=400, detail="The reply still has blanks to fill in"
        )

    _finish(draft_id, "sent", reply.text)

    return {"status": "sent"}


@router.post("/api/drafts/{draft_id}/dismiss")
def dismiss(draft_id: int, body: Dismissal) -> dict:
    _finish(draft_id, "dismissed")

    return {"status": "dismissed"}


@router.post("/api/drafts/{draft_id}/reopen")
def reopen(draft_id: int, body: Reopening) -> dict:
    if not reopen_draft(draft_id):
        raise HTTPException(
            status_code=409, detail="A newer draft already replaced this one"
        )

    return {"status": "waiting"}


def _finish(draft_id: int, status: str, text: str | None = None) -> None:
    if not finish_draft(draft_id, status, text):
        raise HTTPException(
            status_code=409,
            detail="This draft changed. Reload to see the latest version."
        )
