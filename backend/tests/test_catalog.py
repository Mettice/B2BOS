"""Catalog tests with an invented catalog. No Claude call.

Run from backend/:  python -m pytest tests/test_catalog.py
"""
import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import catalog as catalog_api
from app.db.models import Base
from app.repositories import catalog_repository
from app.schemas.catalog import CatalogPages, CatalogProduct
from app.services import catalog_reader, catalog_service
from app.services.catalog_matcher import CatalogMatcher
from app.services.catalog_reader import CatalogError, Page, read_pages


def make_pdf(*pages: list[str]) -> bytes:
    """A small real PDF with lines of text."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        f"<</Type/Pages/Count {len(pages)}/Kids[{kids}]>>",
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"
    ]

    for index, lines in enumerate(pages):
        text = "".join(f"({line}) Tj 0 -20 Td " for line in lines)
        stream = f"BT /F1 12 Tf 50 700 Td {text}ET"
        objects.append(
            f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents "
            f"{5 + 2 * index} 0 R/Resources<</Font<</F1 3 0 R>>>>>>"
        )
        objects.append(
            f"<</Length {len(stream)}>>stream\n{stream}\nendstream"
        )

    output, places = "%PDF-1.4\n", []

    for number, item in enumerate(objects, 1):
        places.append(len(output))
        output += f"{number} 0 obj{item}endobj\n"

    start = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    output += "".join(f"{place:010} 00000 n \n" for place in places)
    output += f"trailer<</Size {len(objects) + 1}/Root 1 0 R>>\n"

    return f"{output}startxref\n{start}\n%%EOF".encode()


def product(name, page=1, details="", category=""):
    return CatalogProduct(
        name=name, page=page, details=details, category=category
    )


@pytest.fixture
def claude(monkeypatch):
    """Answers per call: a list of products, or an error."""
    state = {"answers": [], "calls": []}

    async def ask(content, model):
        state["calls"].append(content)
        answer = state["answers"].pop(0)

        if isinstance(answer, Exception):
            raise answer

        return CatalogPages(products=answer)

    monkeypatch.setattr(catalog_reader, "_ask", ask)

    return state


def test_the_text_of_a_pdf_is_read_by_code():
    pages = catalog_reader.open_catalog(
        make_pdf(["Olive Soap 100g"], ["Rose Soap 200g"])
    )

    assert [page.number for page in pages] == [1, 2]
    assert "Rose Soap 200g" in pages[1].text
    assert not pages[0].has_picture


def test_a_file_that_is_no_pdf_is_refused():
    with pytest.raises(CatalogError):
        catalog_reader.open_catalog(b"hello")


def text_page(number=1, text="Olive Soap 100g 24 per case", picture=False):
    return Page(number, text, text, picture, b"pdf")


def test_an_invented_product_and_an_invented_number_are_dropped(claude):
    claude["answers"] = [[
        product("Olive Soap 100g", details="24 per case"),
        product("Lemon Soap 100g"),
        product("Olive Soap", details="48 per case")
    ]]
    result = asyncio.run(read_pages([text_page()]))

    assert [(p["name"], p["details"]) for p in result.products] == [
        ("Olive Soap 100g", "24 per case"), ("Olive Soap", "")
    ]
    assert result.left_out == 1


def test_only_a_picture_page_is_looked_at(claude):
    claude["answers"] = [[product("Cola 330ml")], [product("Olive Soap 100g")]]
    asyncio.run(read_pages([
        text_page(), text_page(2, "www.example.com", picture=True)
    ]))

    assert sorted(isinstance(c, str) for c in claude["calls"]) == [False, True]


def test_a_photo_with_real_product_names_is_not_looked_at(claude):
    claude["answers"] = [[product("Olive Soap 100g")]]
    result = asyncio.run(read_pages([
        text_page(1, "Olive Soap 100g", picture=True), text_page(2, "")
    ]))

    assert [type(c) for c in claude["calls"]] == [str]
    assert result.empty_pages == [2]


def test_products_hidden_in_the_picture_of_a_text_page_are_found(claude):
    long_text = "We are a trading company with many years of experience. " * 5
    claude["answers"] = [[], [product("Cola 330ml")]]
    result = asyncio.run(read_pages([text_page(1, long_text, True)]))

    assert [p["name"] for p in result.products] == ["Cola 330ml"]


def test_one_bad_page_does_not_cost_the_others(claude):
    claude["answers"] = [
        ValueError("too long"), [product("Olive Soap 100g")], ValueError("bad")
    ]
    result = asyncio.run(read_pages([text_page(1), text_page(2)]))

    assert len(result.products) == 1
    assert result.unread_pages == [2]


MATCHER = CatalogMatcher([
    {"name": "Olive Soap 100g", "category": "Soaps"},
    {"name": "Olive Soap 200g", "category": "Soaps"},
    {"name": "Fizz-Up Lime 330ml", "category": "Soft Drinks"}
])


@pytest.mark.parametrize("asked, carried, similar", [
    ("Olive soap 100 g", ["Olive Soap 100g"], ["Olive Soap 200g"]),
    ("olive soaps", ["Olive Soap 100g", "Olive Soap 200g"], []),
    ("Olive Soap 500g", [], ["Olive Soap 100g", "Olive Soap 200g"]),
    ("soft drinks", ["Fizz-Up Lime 330ml"], []),
    ("Sparkling Water 330ml", [], []),
    ("330ml", [], [])
])
def test_what_we_carry(asked, carried, similar):
    assert MATCHER.look_up(asked) == {"carried": carried, "similar": similar}


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://", poolclass=StaticPool,
        connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    monkeypatch.setattr(
        catalog_repository, "SessionLocal", sessionmaker(bind=engine)
    )
    facts = [{
        "field": "product", "product": None, "value": name,
        "stated_by": "customer"
    } for name in ("Olive Soap 100g", "Sparkling Water 330ml")]

    for name, value in {
        "list_prices": lambda: [],
        "list_business_threads": lambda: [("a", "1"), ("a", "2")],
        "get_latest_draft": lambda *_: None,
        "get_facts_with_dates": lambda *_: facts,
        "load_conversation": lambda _, thread: [{
            "direction": "inbound", "sender": f"{thread}@buyer.example",
            "received_at": "2026-01-01 10:00:00"
        }]
    }.items():
        monkeypatch.setattr(catalog_service, name, value)

    app = FastAPI()
    app.include_router(catalog_api.router)

    # "with" keeps one event loop, so the reading goes on between calls.
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


def upload(client, content=None):
    response = client.put(
        "/api/catalog",
        content=content or make_pdf(["Olive Soap 100g"]),
        headers={
            "Content-Type": "application/pdf",
            "X-File-Name": "Our%20catalog.pdf"
        }
    )

    for _ in range(100):
        if not client.get("/api/catalog/reading").json()["reading"]:
            break

        time.sleep(0.02)

    return response


def test_upload_read_and_download(client, claude):
    claude["answers"] = [[product("Olive Soap 100g")]]
    assert upload(client).status_code == 200

    data = client.get("/api/catalog").json()
    assert data["file"]["name"] == "Our catalog.pdf"
    assert [p["name"] for p in data["products"]] == ["Olive Soap 100g"]
    assert [(w["name"], len(w["contacts"])) for w in data["wanted"]] == [
        ("Sparkling Water 330ml", 2)
    ]
    assert client.get("/api/catalog/file").content.startswith(b"%PDF")


def test_a_failed_upload_keeps_the_old_catalog(client, claude):
    claude["answers"] = [[product("Olive Soap 100g")]]
    upload(client)
    claude["answers"] = [ValueError("no credit")]
    upload(client)

    data = client.get("/api/catalog").json()
    assert "no credit" in data["problem"]
    assert [p["name"] for p in data["products"]] == ["Olive Soap 100g"]
    assert upload(client, b"not a pdf").status_code == 400


def test_an_added_product_is_carried_and_survives_a_new_upload(client, claude):
    claude["answers"] = [[product("Olive Soap 100g")]] * 2
    upload(client)
    client.post("/api/catalog/products", json={
        "name": "Sparkling Water 330ml", "source": "added"
    })
    upload(client)

    data = client.get("/api/catalog").json()
    assert data["wanted"] == []
    assert len(data["products"]) == 2


def test_an_ignored_request_stays_away_but_is_not_carried(client, claude):
    claude["answers"] = [[product("Olive Soap 100g")]]
    upload(client)
    client.post("/api/catalog/products", json={
        "name": "Sparkling Water 330ml", "source": "ignored"
    })

    data = client.get("/api/catalog").json()
    assert data["wanted"] == [] and len(data["products"]) == 1
    asked = catalog_service.check_catalog("a", "1")["asked"]
    assert asked[1]["carried"] == []


def test_without_a_catalog_claude_hears_nothing_about_it(client):
    assert catalog_service.check_catalog("a", "1") is None
