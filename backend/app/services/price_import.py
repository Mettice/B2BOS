"""Read a price list from an Excel file."""
import io
import re
import math
import xlrd
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


COLUMNS = {
    "category": ("category", "brand"),
    "name": ("product", "description", "item", "name", "article"),
    "units_per_case": ("units/case", "units per case", "pieces per case", "pcs/case"),
    "cases_per_pallet": ("cases/pallet", "cases per pallet", "cartons/pallet"),
    "unit_price": ("unit price", "price per unit", "eur/unit", "price eur")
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
    if isinstance(value, str):
        cleaned = re.sub(r"(?:EUR|€|\s)", "", value.strip(), flags=re.I)
        if re.fullmatch(r"\d+(?:[.,]\d+)?", cleaned):
            value = float(cleaned.replace(",", "."))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None

    return float(value) if math.isfinite(value) and value > 0 else None


def _whole(value) -> int | None:
    number = _number(value)

    return int(number) if number and number == int(number) else None


def read_price_list(content: bytes) -> list[dict]:
    try:
        if content.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
            book = xlrd.open_workbook(file_contents=content, on_demand=True)
            try:
                sheets = [[sheet.row_values(i) for i in range(sheet.nrows)] for sheet in book.sheets()]
            finally:
                book.release_resources()
        else:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            try:
                sheets = [list(sheet.iter_rows(values_only=True)) for sheet in workbook.worksheets]
            finally:
                workbook.close()
    except (BadZipFile, InvalidFileException, KeyError, OSError, ValueError, xlrd.XLRDError):
        raise PriceListError("This is not a readable Excel file (.xlsx, .xlsm or .xls)")

    all_products = []
    for rows in sheets:
        columns = None
        products = []

        for row in rows:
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

        all_products.extend(products)

    if all_products:
        return all_products

    raise PriceListError(
        "No products found. The sheet needs a row with the column titles "
        "Product and Unit price."
    )
