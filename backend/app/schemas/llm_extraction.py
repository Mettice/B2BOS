from enum import Enum

from pydantic import BaseModel, Field


class FactField(str, Enum):
    PRODUCT = "product"
    QUANTITY = "quantity"
    PRICE = "price"
    UNITS_PER_CASE = "units_per_case"
    CASES_PER_PALLET = "cases_per_pallet"
    BUDGET = "budget"
    MINIMUM_ORDER = "minimum_order"
    INCOTERM = "incoterm"
    DESTINATION = "destination"
    PAYMENT_TERMS = "payment_terms"
    DELIVERY_DATE = "delivery_date"




class ExtractedFact(BaseModel):
    field: FactField
    

    product: str | None = Field(
        description="The one product this is about, or null for the whole deal"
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

   
    quote: str = Field(
        description="Exact words copied from the current message"
    )


class LLMExtraction(BaseModel):
    facts: list[ExtractedFact]