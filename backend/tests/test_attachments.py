"""Attachment tests with invented files. No Zoho or Claude call.

Run from backend/:  python -m pytest tests/test_attachments.py
"""
import asyncio
import io
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from docx import Document
from fastapi import HTTPException
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Email
from app.repositories import attachment_repository
from app.services import attachment_service, conversation_service
from app.services.attachment_reader import NEEDS_EYES, NOT_READ, read_file
from app.services.attachment_service import conversation_for_claude
from app.services.draft_service import (
    find_new_numbers,
    has_new_files,
    scan_warnings
)
from app.services.fact_extractor import fact_is_in


def excel(rows=(("Product", "Pallets"), ("Olive Soap 100g", 12.0))):
    workbook = Workbook()

    for row in rows:
        workbook.active.append(row)

    file = io.BytesIO()
    workbook.save(file)

    return file.getvalue()


def pdf(text: str) -> bytes:
    """The smallest PDF that holds one line of text."""
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode()
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"
    ]
    result, offsets = b"%PDF-1.4\n", []

    for number, content in enumerate(objects, 1):
        offsets.append(len(result))
        result += b"%d 0 obj%s endobj\n" % (number, content)

    start = len(result)
    result += b"xref\n0 6\n0000000000 65535 f \n"
    result += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)

    return result + (
        b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start
    )


def test_excel_and_csv_become_rows():
    assert read_file("a.xlsx", excel()).text == (
        "Product | Pallets\nOlive Soap 100g | 12"
    )
    assert read_file("a.csv", b"Soap;12\nShampoo;3").text == (
        "Soap | 12\nShampoo | 3"
    )


def test_word_keeps_text_and_tables_in_order():
    document = Document()
    document.add_paragraph("We need:")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Soap", "12 pallets"
    document.add_paragraph("Delivery to Lille")
    file = io.BytesIO()
    document.save(file)

    assert read_file("a.docx", file.getvalue()).text == (
        "We need:\nSoap | 12 pallets\nDelivery to Lille"
    )


def test_a_pdf_with_text_is_read_by_code_and_a_scan_is_not():
    line = "We would like to order 12 pallets of olive soap 100g"

    assert line in read_file("a.pdf", pdf(line)).text
    assert read_file("a.pdf", pdf("")).status == NEEDS_EYES
    assert read_file("a.jpg", b"\xff\xd8\xff...").media_type == "image/jpeg"


@pytest.mark.parametrize("name, content", [
    ("a.xlsx", b"PK broken"), ("a.pdf", b"%PDF broken"),
    ("a.zip", b"PK\x03\x04"), ("a.exe", b"MZ"), ("a.xls", b"\xd0\xcf\x11\xe0"),
    ("a.txt", b"   "), ("noending", b"x")
])
def test_a_bad_file_is_reported_and_never_crashes(name, content):
    result = read_file(name, content)

    assert result.status == NOT_READ and result.problem


def test_a_file_that_explodes_when_unpacked_is_refused():
    file = io.BytesIO()

    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("bomb", b"0" * (101 * 1024 * 1024))

    assert "too large" in read_file("a.xlsx", file.getvalue()).problem


@pytest.fixture
def mailbox(monkeypatch):
    """One email in a database in memory, and a pretend Zoho."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    for module in (attachment_repository, conversation_service):
        monkeypatch.setattr(module, "SessionLocal", factory)

    with factory() as db:
        db.add(Email(
            id=1, account_id="a", message_id="1", folder_id="f",
            thread_id="t", sender="b@example.com",
            recipient="a@example.com", subject="Soap", body="b",
            message_text="See the list", received_at=datetime(2026, 1, 1),
            facts_extracted_at=datetime(2026, 1, 1)
        ))
        db.commit()

    box = SimpleNamespace(files={}, lists=0, failing=False)

    async def fetch_list(*_):
        box.lists += 1

        if box.failing:
            raise HTTPException(status_code=502)

        return [
            {"attachment_id": name, "name": name, "size": len(content)}
            for name, content in box.files.items()
        ]

    async def fetch(*arguments):
        return box.files[arguments[-1]]

    async def scan(*_):
        return "Soap 12 pallets"

    monkeypatch.setattr(attachment_service, "fetch_attachment_list", fetch_list)
    monkeypatch.setattr(attachment_service, "fetch_attachment", fetch)
    monkeypatch.setattr(attachment_service, "read_scan", scan)

    return box


def read():
    asyncio.run(attachment_service.read_new_attachments("a", "t"))

    return conversation_service.load_conversation("a", "t")[0]


def test_files_are_read_once_and_the_facts_are_taken_again(mailbox):
    mailbox.files = {"list.xlsx": excel(), "photo.png": b"\x89PNG"}
    message = read()
    read()

    assert mailbox.lists == 1
    assert message["facts_extracted"] is False
    assert [f["from_scan"] for f in message["attachments"]] == [False, True]
    assert fact_is_in("Olive Soap 100g | 12", message)
    assert find_new_numbers("12 pallets of 100g", [message]) == []
    assert scan_warnings(message) == [
        "photo.png is a picture. Compare its numbers with the file."
    ]


def test_an_email_without_files_changes_nothing(mailbox):
    message = read()

    assert message["attachments"] == []
    assert message["facts_extracted"] is True


def test_a_mailbox_problem_is_tried_three_times(mailbox):
    mailbox.failing = True

    for _ in range(2):
        with pytest.raises(HTTPException):
            read()

    read()
    read()

    assert mailbox.lists == 3


def test_only_a_waiting_draft_is_written_again_for_a_new_file(mailbox):
    mailbox.files = {"list.xlsx": excel()}
    conversation = [read()]
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    def draft(status, minutes):
        return SimpleNamespace(
            status=status, created_at=now + timedelta(minutes=minutes)
        )

    assert has_new_files(draft("waiting", -5), conversation)
    assert not has_new_files(draft("waiting", 5), conversation)
    assert not has_new_files(draft("sent", -5), conversation)


def test_the_newest_file_gets_the_space_first():
    def message(text):
        return {
            "direction": "inbound", "received_at": "", "subject": "",
            "body": "", "attachments": [{
                "name": "a", "text": text, "problem": "", "from_scan": False
            }]
        }

    old, new = conversation_for_claude([message("o" * 50), message("n" * 80)],
                                       budget=100)

    assert new["attachments"][0]["text"] == "n" * 80
    assert old["attachments"][0]["text"] == "o" * 20
    assert old["attachments"][0]["shortened"] is True
