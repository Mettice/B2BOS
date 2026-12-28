from datetime import datetime, timezone

from app.db.database import SessionLocal
from app.db.models import PriceRecord


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_dict(row: PriceRecord) -> dict:
    return {
        "id": row.id,
        "category": row.category,
        "name": row.name,
        "units_per_case": row.units_per_case,
        "case_text": row.case_text,
        "cases_per_pallet": row.cases_per_pallet,
        "unit_price": row.unit_price,
        "updated_at": str(row.updated_at)
    }


def list_prices() -> list[dict]:
    with SessionLocal() as db:
        return [
            _as_dict(row)
            for row in db.query(PriceRecord).order_by(PriceRecord.id)
        ]


def replace_prices(products: list[dict]) -> None:
    """Swap the whole list in one step, so it is never half old."""
    now = _now()

    with SessionLocal() as db:
        db.query(PriceRecord).delete()
        db.add_all([
            PriceRecord(**product, updated_at=now) for product in products
        ])
        db.commit()


def _product_key(product):
    # Keep sizes, punctuation, category and packing distinct. Never fuzzy-match prices.
    def normalized(value):
        return " ".join(str(value or "").split()).casefold()
    return (
        normalized(product["name"]), normalized(product.get("category")),
        product.get("units_per_case"), normalized(product.get("case_text")),
        product.get("cases_per_pallet"),
    )


def merge_prices(products: list[dict]) -> dict:
    """Add products and update exact product/packing matches in one transaction."""
    now = _now()
    added = updated = 0
    with SessionLocal() as db:
        existing = {}
        for row in db.query(PriceRecord).order_by(PriceRecord.id):
            existing.setdefault(_product_key(_as_dict(row)), []).append(row)
        for product in products:
            key = _product_key(product)
            matches = existing.get(key, [])
            if len(matches) > 1:
                raise ValueError(f'Multiple existing rows match "{product["name"]}". Resolve duplicate rows before uploading this product.')
            if matches:
                row = matches[0]
                for field, value in product.items():
                    setattr(row, field, value)
                row.updated_at = now
                updated += 1
            else:
                row = PriceRecord(**product, updated_at=now)
                db.add(row)
                existing[key] = [row]
                added += 1
        db.commit()
    return {"loaded": len(products), "added": added, "updated": updated}


def update_price(price_id: int, unit_price: float | None) -> dict | None:
    with SessionLocal() as db:
        row = db.get(PriceRecord, price_id)

        if row is None:
            return None

        row.unit_price = unit_price
        row.updated_at = _now()
        db.commit()

        return _as_dict(row)
