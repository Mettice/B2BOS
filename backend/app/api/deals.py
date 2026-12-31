"""Every deal with its stage, for the Today and Deals pages."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.repositories.deal_fact_repository import get_facts_with_dates
from app.repositories.deal_outcome_repository import (
    get_outcomes,
    set_outcome
)
from app.repositories.draft_repository import (
    discard_waiting_draft,
    get_latest_draft,
    list_business_threads
)
from app.repositories.price_repository import list_prices
from app.services.conversation_service import load_thread_headers
from app.services.deal_board import build_deal
from app.services.price_matcher import PriceMatcher


router = APIRouter(prefix="/api/deals")


class Outcome(BaseModel):
    account_id: str
    thread_id: str
    outcome: Literal["won", "lost"] | None


@router.get("")
def get_deals() -> list[dict]:
    matcher = PriceMatcher(list_prices())
    outcomes = get_outcomes()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    result = []

    for account_id, thread_id in list_business_threads():
        conversation = load_thread_headers(account_id, thread_id)

        if not conversation:
            continue

        result.append({
            "account_id": account_id,
            "thread_id": thread_id,
            **build_deal(
                conversation,
                get_latest_draft(account_id, thread_id),
                get_facts_with_dates(account_id, thread_id),
                outcomes.get((account_id, thread_id)),
                matcher,
                now
            )
        })

    return sorted(result, key=lambda deal: deal["last_at"], reverse=True)


@router.post("/outcome")
def decide(body: Outcome) -> dict:
    if (body.account_id, body.thread_id) not in list_business_threads():
        raise HTTPException(status_code=404, detail="There is no such deal")

    set_outcome(body.account_id, body.thread_id, body.outcome)
    conversation = load_thread_headers(body.account_id, body.thread_id)

    # A decided deal needs no reminder. An open question stays.
    if body.outcome and conversation[-1]["direction"] == "outbound":
        discard_waiting_draft(body.account_id, body.thread_id)

    return {"outcome": body.outcome}
