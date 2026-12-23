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


def update_price(price_id: int, unit_price: float | None) -> dict | None:
    with SessionLocal() as db:
        row = db.get(PriceRecord, price_id)

        if row is None:
            return None

        row.unit_price = unit_price
        row.updated_at = _now()
        db.commit()

        return _as_dict(row)
