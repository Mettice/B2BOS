from enum import Enum
from pydantic import BaseModel, Field


class EmailCategory(str, Enum):
    QUOTATION_REQUEST = "quotation_request"
    PRODUCT_INQUIRY = "product_inquiry"
    PRICE_NEGOTIATION = "price_negotiation"
    ORDER_CONFIRMATION = "order_confirmation"
    ORDER_STATUS = "order_status"
    SUPPLIER_OFFER = "supplier_offer"
    COMPLAINT = "complaint"
    PAYMENT_INQUIRY = "payment_inquiry"
    LOGISTICS_INQUIRY = "logistics_inquiry"
    FOLLOW_UP = "follow_up"
    NEWSLETTER = "newsletter"
    SPAM = "spam"
    OTHER = "other"


class EmailPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class EmailClassification(BaseModel):
    category: EmailCategory
    intent: str = Field(
        description="The main purpose of the email"
    )
    priority: EmailPriority
    requires_response: bool
    summary: str = Field(
        description="A concise summary of the email"
    )