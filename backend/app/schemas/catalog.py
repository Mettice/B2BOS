from pydantic import BaseModel, Field


class CatalogProduct(BaseModel):
    page: int
    category: str = Field(
        description="The heading it stands under, or empty"
    )
    name: str = Field(
        description="Brand, product, variant and size, as written"
    )
    details: str = Field(
        description="Pack, pallet, label languages and the like, or empty"
    )


class CatalogPages(BaseModel):
    products: list[CatalogProduct]
