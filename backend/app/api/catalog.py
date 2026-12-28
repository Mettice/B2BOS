"""The catalog page: upload the PDF, see its products and what is missing."""
from typing import Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.repositories.catalog_repository import (
    add_catalog_row,
    get_catalog_file,
    get_catalog_info,
    list_catalog_products,
    remove_catalog_row
)
from app.services.catalog_reader import CatalogError
from app.services.catalog_service import (
    get_reading,
    list_wanted,
    start_reading
)


MAX_FILE_SIZE = 40 * 1024 * 1024

router = APIRouter(prefix="/api/catalog")


class NewRow(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    details: str = Field(default="", max_length=500)
    source: Literal["added", "ignored"]


@router.get("")
def get_catalog() -> dict:
    return {
        "file": get_catalog_info(),
        **get_reading(),
        "products": list_catalog_products(),
        "wanted": list_wanted()
    }


@router.get("/reading")
def reading() -> dict:
    return get_reading()


@router.put("")
async def upload(request: Request) -> dict:
    """Start reading a new catalog. The old one stays until it is done."""
    # The content type also stops other websites from posting here.
    if request.headers.get("content-type") != "application/pdf":
        raise HTTPException(status_code=415, detail="Send a PDF file")

    content = bytearray()

    async for chunk in request.stream():
        content += chunk

        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413, detail="The file is larger than 40 MB"
            )

    name = unquote(request.headers.get("x-file-name", ""))[:150].strip()

    try:
        await start_reading(name or "Catalog.pdf", bytes(content))
    except CatalogError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return get_reading()


@router.get("/file")
def download() -> Response:
    file = get_catalog_file()

    if file is None:
        raise HTTPException(status_code=404, detail="There is no catalog yet")

    name, content = file

    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition":
                f"attachment; filename*=UTF-8''{quote(name, safe='')}"
        }
    )


@router.post("/products")
def add(body: NewRow) -> dict:
    name = " ".join(body.name.split())

    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Type a product name")

    return add_catalog_row(name, body.details.strip(), body.source)


@router.delete("/products/{row_id}")
def remove(row_id: int) -> dict:
    if not remove_catalog_row(row_id):
        raise HTTPException(
            status_code=404, detail="This product is no longer in the list"
        )

    return {"removed": row_id}
