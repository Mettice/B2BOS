"""The price list: reference prices, EXW, that the person can change."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.repositories.price_repository import (
    list_prices,
    merge_prices,
    update_price
)
from app.services.price_import import PriceListError, read_price_list
from app.services.price_matcher import PriceMatcher, with_totals


EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EXCEL_TYPES = {EXCEL, "application/vnd.ms-excel", "application/vnd.ms-excel.sheet.macroenabled.12"}
MAX_FILE_SIZE = 5 * 1024 * 1024

router = APIRouter(prefix="/api/prices")


class NewPrice(BaseModel):
    # None means "on request".
    unit_price: float | None = Field(gt=0, lt=1_000_000)


class Texts(BaseModel):
    texts: list[str] = Field(max_length=60)


@router.get("")
def get_prices() -> list[dict]:
    return [with_totals(product) for product in list_prices()]


@router.put("")
async def upload(request: Request) -> dict:
    """Add an Excel list without removing products from earlier uploads."""
    # The content type also stops other websites from posting here.
    if request.headers.get("content-type", "").split(";")[0].lower() not in EXCEL_TYPES:
        raise HTTPException(status_code=415, detail="Send an .xlsx, .xlsm or .xls file")

    content = bytearray()

    async for chunk in request.stream():
        content += chunk

        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413, detail="The file is larger than 5 MB"
            )

    try:
        products = read_price_list(bytes(content))
    except PriceListError as exc:
        # The old list stays in place.
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        return merge_prices(products)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.patch("/{price_id}")
def change_price(price_id: int, body: NewPrice) -> dict:
    product = update_price(price_id, body.unit_price)

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="This product is no longer in the list. Reload the page."
        )

    return with_totals(product)


@router.post("/match")
def match(body: Texts) -> list[dict]:
    """The likely products for each blank of a reply."""
    matcher = PriceMatcher(list_prices())
    result = []

    for text in body.texts:
        found = matcher.match(text[:300])
        result.append({
            "sure": found["sure"],
            "products": [with_totals(p) for p in found["products"]]
        })

    return result
