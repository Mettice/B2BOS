from enum import Enum

from pydantic import BaseModel, Field


class ContactType(str, Enum):
    BUYER = "buyer"
    SUPPLIER = "supplier"
    OTHER = "other"


class Urgency(str, Enum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class ReplyDraft(BaseModel):
    contact_type: ContactType = Field(
        description="buyer wants to buy from us, supplier wants to sell to us"
    )
    urgency: Urgency
    urgency_reason: str = Field(
        description="Why it is high, in under 12 words, otherwise empty"
    )
    customer_wants: str = Field(
        description="One or two sentences, in English"
    )
    missing_information: list[str] = Field(
        description="What we still need from them, in English"
    )
    points_to_check: list[str] = Field(
        description="At most three, the riskiest first, in English"
    )
    draft: str = Field(
        description="The reply, in the language of their last message"
    )
