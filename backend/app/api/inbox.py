"""The approval page and the data behind it."""
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.repositories.draft_repository import (
    finish_draft,
    list_waiting_drafts
)
from app.services.conversation_service import load_conversation


PAGE = Path(__file__).parent.parent / "static" / "inbox.html"
LOCAL_HOSTS = {"localhost", "127.0.0.1"}
BLANK = re.compile(r"\[[^\[\]]+\]")

TYPE_ORDER = {"buyer": 0, "other": 1, "supplier": 2}
URGENCY_ORDER = {"high": 0, "normal": 1, "low": 2}


def only_this_computer(request: Request) -> None:
    """There is no login yet, so customer emails must not leave this machine.

    Replace this with a real login before putting the app online.
    """
    client = request.client.host if request.client else ""

    if (
        request.url.hostname not in LOCAL_HOSTS
        or client not in LOCAL_HOSTS
    ):
        raise HTTPException(
            status_code=403,
            detail="This page only works on the computer that runs the app"
        )


router = APIRouter(dependencies=[Depends(only_this_computer)])


class SentReply(BaseModel):
    text: str


class Dismissal(BaseModel):
    # A JSON body stops other websites from posting to this address.
    dismiss: bool


@router.get("/inbox")
def inbox_page():
    return FileResponse(PAGE, headers={"Cache-Control": "no-store"})


@router.get("/api/drafts")
def get_drafts() -> list[dict]:
    result = []

    for draft in list_waiting_drafts():
        conversation = load_conversation(draft.account_id, draft.thread_id)
        latest = conversation[-1]

        result.append({
            "id": draft.id,
            "contact": latest["sender"],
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
            "conversation": [
                {
                    "direction": message["direction"],
                    "sender": message["sender"],
                    "received_at": message["received_at"],
                    "body": message["body"]
                }
                for message in conversation
            ]
        })

    return sorted(result, key=lambda item: (
        TYPE_ORDER.get(item["contact_type"], 1),
        URGENCY_ORDER.get(item["urgency"], 1),
        item["waiting_since"]
    ))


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


def _finish(draft_id: int, status: str, text: str | None = None) -> None:
    if not finish_draft(draft_id, status, text):
        raise HTTPException(
            status_code=409,
            detail="This draft changed. Reload to see the latest version."
        )
