from enum import Enum

from pydantic import BaseModel, Field


class FactField(str, Enum):
    PRODUCT = "product"
    QUANTITY = "quantity"
    PRICE = "price"
    BUDGET = "budget"
    MINIMUM_ORDER = "minimum_order"
    INCOTERM = "incoterm"
    DESTINATION = "destination"
    PAYMENT_TERMS = "payment_terms"
    DELIVERY_DATE = "delivery_date"


class FactStatus(str, Enum):
    PROPOSED = "proposed"
    AGREED = "agreed"
    REPLACED = "replaced"


class ExtractedFact(BaseModel):
    field: FactField
    status: FactStatus

    product: str | None = Field(
        description="Product this is about, or null for the whole deal"
    )
    value: str = Field(
        description="The value as written in the email"
    )
    amount: float | None = Field(
        description="The number, or the lowest one in a range"
    )
    amount_max: float | None = Field(
        description="The highest number in a range, otherwise null"
    )
    unit: str | None = Field(
        description="Such as pallets, boxes or units"
    )
    currency: str | None = Field(
        description="Three-letter code such as EUR"
    )

    message_id: str = Field(
        description="ID of the email that states this"
    )
    quote: str = Field(
        description="Exact words copied from that email"
    )


class LLMExtraction(BaseModel):
    facts: list[ExtractedFact]