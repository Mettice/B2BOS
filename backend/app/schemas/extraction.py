from enum import Enum
from pydantic import BaseModel, Field


class InformationStatus(str, Enum):
    CONFIRMED = "confirmed"
    PROPOSED = "proposed"
    HISTORICAL = "historical"
    PENDING_CONFIRMATION = "pending_confirmation"
    UNKNOWN = "unknown"
    CONFLICTING = "conflicting"


class ConversationStatus(str, Enum):
    AWAITING_CUSTOMER = "awaiting_customer"
    AWAITING_COMPANY = "awaiting_company"
    AWAITING_EXTERNAL = "awaiting_external"
    UNDER_NEGOTIATION = "under_negotiation"
    ORDER_CONFIRMED = "order_confirmed"
    CLOSED = "closed"
    NEEDS_REVIEW = "needs_review"


class ProductRequirement(BaseModel):
    product_name: str | None = None
    brand: str | None = None
    variant: str | None = None
    size: str | None = None
    packaging: str | None = None

    quantity: float | None = Field(default=None, gt=0)
    quantity_unit: str | None = None

    quantity_status: InformationStatus = (
        InformationStatus.UNKNOWN
    )

    size_status: InformationStatus = (
        InformationStatus.UNKNOWN
    )

    target_price: float | None = Field(default=None, ge=0)
    currency: str | None = None
    ean_code: str | None = None


class DeliveryDetails(BaseModel):
    country: str | None = None
    city: str | None = None
    postal_code: str | None = None
    address: str | None = None
    incoterm: str | None = None
    delivery_timeframe: str | None = None

    destination_status: InformationStatus = (
        InformationStatus.UNKNOWN
    )

    incoterm_status: InformationStatus = (
        InformationStatus.UNKNOWN
    )


class CommercialTerms(BaseModel):
    total_quantity: float | None = Field(default=None, gt=0)
    quantity_unit: str | None = None

    quantity_status: InformationStatus = (
        InformationStatus.UNKNOWN
    )

    budget_min: float | None = Field(default=None, ge=0)
    budget_max: float | None = Field(default=None, ge=0)
    currency: str | None = None

    budget_status: InformationStatus = (
        InformationStatus.UNKNOWN
    )

    payment_terms: str | None = None

    payment_terms_status: InformationStatus = (
        InformationStatus.UNKNOWN
    )

    expected_order_date: str | None = None
    minimum_order_accepted: bool | None = None


class InformationEvidence(BaseModel):
    field: str
    message_id: str
    evidence: str

    source_role: str | None = None

    status: InformationStatus = (
        InformationStatus.UNKNOWN
    )


class RequirementChange(BaseModel):
    field: str
    previous_value: str
    new_value: str
    message_id: str


class ConversationState(BaseModel):
    status: ConversationStatus

    latest_message_direction: str

    requires_company_response: bool

    next_action: str | None = None

    awaiting_from_customer: list[str] = Field(
        default_factory=list
    )

    awaiting_from_company: list[str] = Field(
        default_factory=list
    )


class EmailExtraction(BaseModel):
    customer_name: str | None = None
    company_name: str | None = None

    products: list[ProductRequirement] = Field(
        default_factory=list
    )

    delivery: DeliveryDetails = Field(
        default_factory=DeliveryDetails
    )

    commercial_terms: CommercialTerms = Field(
        default_factory=CommercialTerms
    )

    conversation_state: ConversationState

    additional_requirements: list[str] = Field(
        default_factory=list
    )

    missing_information: list[str] = Field(
        default_factory=list
    )

    uncertain_information: list[str] = Field(
        default_factory=list
    )

    changes: list[RequirementChange] = Field(
        default_factory=list
    )

    evidence: list[InformationEvidence] = Field(
        default_factory=list
    )