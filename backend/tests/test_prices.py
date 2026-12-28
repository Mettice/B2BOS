"""Price list tests with invented products.

Run from backend/:  python -m pytest tests/test_prices.py
"""
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import prices
from app.db.models import Base
from app.repositories import price_repository
from app.services.price_matcher import PriceMatcher, with_totals


ROWS = [
    ("Sweets", "Nocci Cream 200g", 9, 165, 1.5),
    ("Sweets", "Nocci Cream 750g", 6, 126, 3.65),
    ("Sweets", "Nocci Cream Biscuits 304g", 10, 56, 4.4),
    ("Drinks", "Fizz-Up Original 330ml", 24, 110, 0.415),
    ("Drinks", "Fizz-Up Lime 330ml", 24, 110, 0.4),
    ("Drinks", "Bullo 250ml", 24, 108, 0.9),
    ("Drinks", "Bullo Sugarfree 250ml", 24, 108, 0.9),
    ("Drinks", "Still Water 1,5l", 6, 84, 0.3),
    ("Home", "Cleano Lemon 5l", 2, 60, "On request"),
    ("Home", "Tall Jar 810g", 6, 12, 10.72),
    ("Home", "Tall Jar 810g", 6, 45, 10.7),
    ("Bars", "Barro 51g", "12x24", "—", 0.4)
]


def excel(rows=ROWS, titles=(
    "Category", "Product", "Units/case", "Cases/pallet", "Unit price (€)"
)):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["A price list"])
    sheet.append(titles)

    for row in rows:
        sheet.append(row)

    sheet.append([])
    sheet.append(["A note under the table"])
    file = io.BytesIO()
    workbook.save(file)

    return file.getvalue()


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://", poolclass=StaticPool,
        connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    monkeypatch.setattr(
        price_repository, "SessionLocal", sessionmaker(bind=engine)
    )
    app = FastAPI()
    app.include_router(prices.router)

    return TestClient(app, base_url="http://localhost")


def upload(client, content, kind=prices.EXCEL):
    return client.put(
        "/api/prices", content=content, headers={"content-type": kind}
    )


def match(client, text):
    return client.post("/api/prices/match", json={"texts": [text]}).json()[0]


def test_the_excel_file_is_loaded_with_case_and_pallet_prices(client):
    assert upload(client, excel()).json() == {"loaded": len(ROWS), "added": len(ROWS), "updated": 0}
    found = {p["name"]: p for p in client.get("/api/prices").json()}

    assert found["Nocci Cream 750g"]["prices"] == {
        "unit": "3.65", "case": "21.90", "pallet": "2759.40"
    }
    assert found["Fizz-Up Original 330ml"]["prices"]["unit"] == "0.415"
    assert found["Cleano Lemon 5l"]["prices"]["unit"] is None
    assert found["Barro 51g"]["case_text"] == "12x24"
    assert found["Barro 51g"]["prices"]["case"] is None


def test_a_bad_file_leaves_the_old_list_in_place(client):
    upload(client, excel())

    assert upload(client, b"not excel").status_code == 400
    assert upload(client, excel(titles=("a", "b", "c", "d", "e"))
                  ).status_code == 400
    assert upload(client, excel(), "text/plain").status_code == 415
    assert len(client.get("/api/prices").json()) == len(ROWS)


def test_a_price_can_be_changed(client):
    upload(client, excel())
    first = client.get("/api/prices").json()[0]
    changed = client.patch(
        f"/api/prices/{first['id']}", json={"unit_price": 2}
    )

    assert changed.json()["prices"]["case"] == "18.00"
    assert client.patch(
        f"/api/prices/{first['id']}", json={"unit_price": -1}
    ).status_code == 422


@pytest.mark.parametrize("text, name", [
    ("Nocci Cream 750g", "Nocci Cream 750g"),
    ("per case, nocci cream 0.75 kg, EXW", "Nocci Cream 750g"),
    ("Fizz Up Lime 33cl", "Fizz-Up Lime 330ml"),
    ("Bullo 250 ml", "Bullo 250ml"),
    ("still water 1.5L", "Still Water 1,5l")
])
def test_a_clear_product_is_found(client, text, name):
    upload(client, excel())
    found = match(client, text)

    assert found["sure"] and found["products"][0]["name"] == name


@pytest.mark.parametrize("text", [
    "Nocci Cream",             # three sizes
    "Nocci Cream 400g",        # a size we do not have
    "Fizz-Up 330ml",           # two flavours
    "Tall Jar 810g",           # listed twice with other pallets
    "Cleano Lemon 5l",         # no price
    "Other brand 330ml",       # only the size fits
    "per pallet, EXW",
    ""
])
def test_a_doubtful_product_is_never_sure(client, text):
    upload(client, excel())

    assert match(client, text)["sure"] is False


def test_an_empty_list_is_fine():
    assert PriceMatcher([]).match("Soap 100g") == {
        "sure": False, "products": []
    }


def test_new_file_keeps_every_previous_product(client):
    upload(client, excel())
    assert upload(client, excel(rows=[('New', 'New product', 6, 40, 2.5)])).json() == {'loaded': 1, 'added': 1, 'updated': 0}
    assert len(client.get('/api/prices').json()) == len(ROWS) + 1
    assert client.get('/api/prices').json()[-1]['name'] == 'New product'


def test_alternative_headings_text_prices_and_multiple_sheets(client):
    book = Workbook()
    sheet = book.active
    sheet.append(['Item', 'Price per unit', 'Units per case'])
    sheet.append(['Synthetic A', 'EUR 1,25', '12'])
    sheet = book.create_sheet('Drinks')
    sheet.append(['Description', 'Unit price'])
    sheet.append(['Synthetic B', 2])
    data = io.BytesIO(); book.save(data)
    assert upload(client, data.getvalue()).json() == {'loaded': 2, 'added': 2, 'updated': 0}
    rows = client.get('/api/prices').json()
    assert rows[0]['prices']['case'] == '15.00'


def test_macro_excel_content_type_is_accepted(client):
    assert upload(client, excel(), 'application/vnd.ms-excel.sheet.macroEnabled.12').status_code == 200


def test_reupload_updates_exact_matches_without_duplicates_or_id_changes(client):
    upload(client, excel())
    before = client.get('/api/prices').json()
    result = upload(client, excel(rows=[('Sweets', 'Nocci Cream 200g', 9, 165, 2.0)])).json()
    after = client.get('/api/prices').json()
    assert result == {'loaded': 1, 'added': 0, 'updated': 1}
    assert len(after) == len(before)
    assert after[0]['id'] == before[0]['id']
    assert after[0]['prices']['unit'] == '2.00'
    assert after[1:] == before[1:]


def test_same_name_with_different_packing_is_kept_separate(client):
    upload(client, excel(rows=[('Sweets', 'Synthetic product', 6, 40, 2.0)]))
    upload(client, excel(rows=[('Sweets', 'Synthetic product', 12, 40, 1.0)]))
    assert len(client.get('/api/prices').json()) == 2


def test_multiple_uploads_then_bad_file_preserve_all_saved_prices(client):
    upload(client, excel(rows=[('A', 'Synthetic A', 6, 40, 2.0)]))
    upload(client, excel(rows=[('B', 'Synthetic B', 6, 40, 3.0)]))
    before = client.get('/api/prices').json()
    assert upload(client, b'broken file').status_code == 400
    assert client.get('/api/prices').json() == before
