"""Read a price list from an Excel file."""
import io
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


COLUMNS = {
    "category": ("category", "brand"),
    "name": ("product", "description"),
    "units_per_case": ("units/case",),
    "cases_per_pallet": ("cases/pallet",),
    "unit_price": ("unit price",)
}


class PriceListError(ValueError):
    """The message is shown to the person who uploaded the file."""


def _find_columns(row: tuple) -> dict | None:
    titles = [str(cell or "").strip().lower() for cell in row]
    found = {}

    for field, names in COLUMNS.items():
        for index, title in enumerate(titles):
            if title.startswith(names):
                found[field] = index
                break

    return found if {"name", "unit_price"} <= set(found) else None


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None

    return float(value) if value > 0 else None


def _whole(value) -> int | None:
    number = _number(value)

    return int(number) if number and number == int(number) else None


def read_price_list(content: bytes) -> list[dict]:
    try:
        workbook = load_workbook(
            io.BytesIO(content), read_only=True, data_only=True
        )
    except (BadZipFile, InvalidFileException, KeyError, OSError, ValueError):
        raise PriceListError("This is not an Excel file (.xlsx)")

    for sheet in workbook.worksheets:
        columns = None
        products = []

        for row in sheet.iter_rows(values_only=True):
            if columns is None:
                columns = _find_columns(row)
                continue

            def cell(field):
                index = columns.get(field)
                return (
                    row[index] if index is not None and index < len(row)
                    else None
                )

            name = " ".join(str(cell("name") or "").split())

            if not name:
                continue

            case = cell("units_per_case")

            products.append({
                "category": str(cell("category") or "").strip(),
                "name": name,
                "units_per_case": _whole(case),
                # Such as "12x24", which has no single number.
                "case_text": case.strip() if isinstance(case, str) else "",
                "cases_per_pallet": _whole(cell("cases_per_pallet")),
                "unit_price": _number(cell("unit_price"))
            })

        if products:
            return products

    raise PriceListError(
        "No products found. The sheet needs a row with the column titles "
        "Product and Unit price."
    )
