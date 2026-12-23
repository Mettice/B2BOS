from app.services.deal_summary import build_deal_note


def fact(email, field, value, side="customer", product=None):
    return {
        "email_id": email, "field": field, "value": value,
        "product": product, "stated_by": side, "quote": value,
        "received_at": f"2026-01-0{email} 10:00:00"
    }


def box(facts, name):
    return next(b for b in build_deal_note(facts) if b["name"] == name)


def test_the_newest_email_of_each_side_is_shown():
    facts = [
        fact(1, "quantity", "10 boxes"),
        fact(2, "quantity", "4 pallets"),
        fact(3, "quantity", "4 pallets minimum", side="company")
    ]
    quantity = box(facts, "Quantity")

    assert quantity["customer"]["values"] == ["4 pallets"]
    assert quantity["company"]["values"] == ["4 pallets minimum"]
    assert len(quantity["sources"]) == 3


def test_a_long_list_is_shortened():
    facts = [
        fact(1, "price", f"EUR {n}", "company", f"Soap {n}") for n in range(5)
    ]
    price = box(facts, "Price")

    assert price["company"]["values"][0] == "Soap 0: EUR 0"
    assert price["company"]["more"] == 2
    assert box(facts, "Goods")["company"]["more"] == 2


def test_different_delivery_terms_are_flagged():
    asked = fact(1, "incoterm", "DAP")

    assert box([asked, fact(2, "incoterm", "EXW Prague", "company")],
               "Delivery terms")["differs"]
    assert not box([asked, fact(2, "incoterm", "dap", "company")],
                   "Delivery terms")["differs"]
    assert not box([asked], "Delivery terms")["differs"]


def test_empty_boxes_show_only_when_they_matter():
    names = [b["name"] for b in build_deal_note([])]

    assert "Destination" in names
    assert "Budget" not in names


def test_one_product_is_not_repeated_in_every_box():
    one = [fact(1, "price", "EUR 4", product="Soap")]
    two = one + [fact(1, "price", "EUR 5", product="Shampoo")]

    assert box(one, "Price")["customer"]["values"] == ["EUR 4"]
    assert box(two, "Price")["customer"]["values"][0] == "Soap: EUR 4"
