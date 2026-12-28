"""Synthetic browser verification of selecting multiple price files."""
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright

with sync_playwright() as playwright:
    browser=playwright.chromium.launch(channel="chrome")
    for width in (1366,390):
        page=browser.new_page(viewport={"width":width,"height":900})
        rows=[]; uploads=[]; errors=[]
        page.on("pageerror",lambda error: errors.append(str(error)))
        def prices(route):
            if route.request.method=="GET": return route.fulfill(json=rows)
            uploads.append(route.request.post_data_buffer)
            if len(uploads)==2:
                return route.fulfill(status=400,json={"detail":"Synthetic unreadable workbook"})
            n=len(uploads)
            rows.append({"id":n,"category":"Synthetic","name":f"Synthetic product {n}","units_per_case":6,"cases_per_pallet":40,"case_text":"","updated_at":"2026-12-28","prices":{"unit":"1.00","case":"6.00","pallet":"240.00"}})
            route.fulfill(json={"loaded":1,"added":1,"updated":0})
        page.route("**/api/prices",prices)
        page.goto("http://127.0.0.1:8765/#prices")
        page.locator("#upload").wait_for()
        assert page.locator("#price-file").get_attribute("multiple") is not None
        page.locator("#price-file").set_input_files([{"name":name,"mimeType":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","buffer":name.encode()} for name in ("first.xlsx","bad.xlsx","third.xlsx")])
        page.get_by_role("status").filter(has_text="third.xlsx").wait_for()
        result=page.get_by_role("status").filter(has_text="first.xlsx").inner_text()
        assert "first.xlsx: 1 added" in result and "bad.xlsx: not imported" in result and "third.xlsx: 1 added" in result
        assert len(uploads)==3 and len(rows)==2
        assert page.locator("#price-rows tr").count()==2
        assert page.locator("#upload").is_enabled()
        assert not errors, errors
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        artifact=Path(tempfile.gettempdir())/f"tradeai-multi-excel-{width}.png"
        page.screenshot(path=str(artifact),full_page=True)
        print(f"PASS: {width}px multi-file selection, failure reporting, remaining files imported; screenshot {artifact}")
        page.close()
    browser.close()
