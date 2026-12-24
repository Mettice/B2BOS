"""Turn a file into text with plain code.

Files with real text are read here, so nothing can be misread. Scans and
photos have no text: they come back as NEEDS_EYES and Claude reads them.
"""
import csv
import io
import re
import zipfile
from dataclasses import dataclass

import xlrd
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook
from pypdf import PdfReader


READ, NEEDS_EYES, NOT_READ = "read", "needs_eyes", "not_read"

MAX_TEXT = 60_000
MAX_ROWS, MAX_COLUMNS = 3000, 40
MAX_PAGES, MAX_SCAN_PAGES = 100, 20
MAX_UNZIPPED = 100 * 1024 * 1024

IMAGES = {
    b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg",
    b"GIF8": "image/gif"
}


@dataclass
class FileText:
    status: str
    text: str = ""
    problem: str = ""
    media_type: str = ""


def _cell(value) -> str:
    if value is None:
        return ""

    if isinstance(value, float) and value.is_integer():
        value = int(value)

    return " ".join(str(value).split())


def _rows_to_text(rows) -> str:
    lines = []

    for number, row in enumerate(rows):
        if number >= MAX_ROWS:
            break

        cells = [_cell(value) for value in list(row)[:MAX_COLUMNS]]

        while cells and not cells[-1]:
            cells.pop()

        if any(cells):
            lines.append(" | ".join(cells))

    return "\n".join(lines)


def _sheets_to_text(sheets: list[tuple[str, str]]) -> str:
    filled = [(name, text) for name, text in sheets if text]

    if len(filled) == 1:
        return filled[0][1]

    return "\n\n".join(f"Sheet {name}\n{text}" for name, text in filled)


def _read_excel(content: bytes) -> str:
    workbook = load_workbook(
        io.BytesIO(content), read_only=True, data_only=True
    )

    return _sheets_to_text([
        (sheet.title, _rows_to_text(sheet.iter_rows(values_only=True)))
        for sheet in workbook.worksheets
    ])


def _read_old_excel(content: bytes) -> str:
    workbook = xlrd.open_workbook(file_contents=content)

    return _sheets_to_text([
        (sheet.name, _rows_to_text(
            sheet.row_values(index) for index in range(sheet.nrows)
        ))
        for sheet in workbook.sheets()
    ])


def _read_word(content: bytes) -> str:
    lines = []

    for block in Document(io.BytesIO(content)).iter_inner_content():
        if isinstance(block, Paragraph):
            lines.append(block.text)
        elif isinstance(block, Table):
            lines.append(_rows_to_text(
                [cell.text for cell in row.cells] for row in block.rows
            ))

    return "\n".join(line for line in lines if line.strip())


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue

    return content.decode("latin-1")


def _read_csv(content: bytes) -> str:
    text = _decode(content)

    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
    except csv.Error:
        return text

    return _rows_to_text(csv.reader(io.StringIO(text), dialect))


def _read_pdf(content: bytes) -> FileText:
    reader = PdfReader(io.BytesIO(content))

    if reader.is_encrypted and not reader.decrypt(""):
        return FileText(NOT_READ, problem="It is protected by a password")

    pages = len(reader.pages)

    if pages > MAX_PAGES:
        return FileText(NOT_READ, problem=f"It has {pages} pages")

    # "layout" keeps the columns of a table next to each other.
    text = "\n".join(
        page.extract_text(extraction_mode="layout") for page in reader.pages
    )
    text = "\n".join(
        re.sub(r" {2,}", "  ", line.strip())
        for line in text.splitlines() if line.strip()
    )

    if len("".join(text.split())) >= 40 * pages:
        return FileText(READ, text)

    if pages > MAX_SCAN_PAGES:
        return FileText(NOT_READ, problem=f"It is a scan of {pages} pages")

    return FileText(NEEDS_EYES, media_type="application/pdf")


def _unzipped_size(content: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return sum(item.file_size for item in archive.infolist())


def _read(name: str, content: bytes) -> FileText:
    ending = name.rsplit(".", 1)[-1].lower() if "." in name else ""

    if content.startswith(b"%PDF"):
        return _read_pdf(content)

    for start, media_type in IMAGES.items():
        if content.startswith(start):
            return FileText(NEEDS_EYES, media_type=media_type)

    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return FileText(NEEDS_EYES, media_type="image/webp")

    if content.startswith(b"PK") and ending in ("xlsx", "xlsm", "docx"):
        # A small file can hide gigabytes.
        if _unzipped_size(content) > MAX_UNZIPPED:
            return FileText(NOT_READ, problem="It is too large when unpacked")

        reader = _read_word if ending == "docx" else _read_excel
        return FileText(READ, reader(content))

    if content.startswith(b"\xd0\xcf\x11\xe0") and ending == "xls":
        return FileText(READ, _read_old_excel(content))

    if ending == "csv":
        return FileText(READ, _read_csv(content))

    if ending == "txt":
        return FileText(READ, _decode(content))

    return FileText(NOT_READ, problem="This type of file can't be read yet")


def read_file(name: str, content: bytes) -> FileText:
    try:
        result = _read(name, content)

    except Exception:
        # Files come from strangers and can be broken in many ways.
        return FileText(NOT_READ, problem="The file is damaged or protected")

    if result.status == READ and not result.text.strip():
        return FileText(NOT_READ, problem="The file is empty")

    result.text = result.text.replace("\x00", "")[:MAX_TEXT]

    return result
