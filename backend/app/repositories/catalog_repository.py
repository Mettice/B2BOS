from datetime import datetime, timezone

from app.db.database import SessionLocal
from app.db.models import CatalogProductRecord, CatalogRecord


def _as_dict(row: CatalogProductRecord) -> dict:
    return {
        key: getattr(row, key) for key in
        ("id", "category", "name", "details", "page", "source")
    }


def get_catalog_info() -> dict | None:
    """Everything but the file itself, which can be large."""
    with SessionLocal() as db:
        row = db.query(
            CatalogRecord.name, CatalogRecord.pages,
            CatalogRecord.unread_pages, CatalogRecord.empty_pages,
            CatalogRecord.left_out,
            CatalogRecord.uploaded_at
        ).first()

    return None if row is None else {
        **row._asdict(), "uploaded_at": str(row.uploaded_at)
    }


def get_catalog_file() -> tuple[str, bytes] | None:
    with SessionLocal() as db:
        row = db.query(CatalogRecord.name, CatalogRecord.content).first()

    return None if row is None else (row.name, row.content)


def list_catalog_rows() -> list[dict]:
    with SessionLocal() as db:
        return [
            _as_dict(row) for row in db.query(CatalogProductRecord).order_by(
                CatalogProductRecord.page, CatalogProductRecord.id
            )
        ]


def list_catalog_products() -> list[dict]:
    return [row for row in list_catalog_rows() if row["source"] != "ignored"]


def replace_catalog(
    name: str,
    content: bytes,
    pages: int,
    products: list[dict],
    unread_pages: list[int],
    empty_pages: list[int],
    left_out: int
) -> None:
    """Swap the catalog in one step. Products a person added stay."""
    with SessionLocal() as db:
        db.query(CatalogRecord).delete()
        db.query(CatalogProductRecord).filter_by(source="file").delete()
        db.add(CatalogRecord(
            name=name, content=content, pages=pages,
            unread_pages=unread_pages, empty_pages=empty_pages,
            left_out=left_out,
            uploaded_at=datetime.now(timezone.utc).replace(tzinfo=None)
        ))
        db.add_all([
            CatalogProductRecord(**product, source="file")
            for product in products
        ])
        db.commit()


def add_catalog_row(name: str, details: str, source: str) -> dict:
    with SessionLocal() as db:
        row = CatalogProductRecord(
            category="", name=name, details=details, page=None, source=source
        )
        db.add(row)
        db.commit()

        return _as_dict(row)


def remove_catalog_row(row_id: int) -> bool:
    with SessionLocal() as db:
        removed = db.query(CatalogProductRecord).filter_by(id=row_id).delete()
        db.commit()

    return bool(removed)
