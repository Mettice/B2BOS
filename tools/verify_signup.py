"""Verify the self-service flow using disposable data and simulated Zoho consent."""
from pathlib import Path
import tempfile
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from verify_workspaces import run_demo


def verify(origin):
    output=Path(tempfile.gettempdir())/"tradeai-review-verification"
    output.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",args=["--disable-lcd-text"])
        errors=[]
        page=browser.new_page(viewport={"width":1366,"height":870})
        page.set_default_timeout(6500)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.route("**/*",lambda r:r.continue_() if urlparse(r.request.url).netloc==urlparse(origin).netloc else r.abort())

        def shot(name):
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=output/("signup-"+name+".png"),full_page=True)

        page.goto(origin+"/login")
        page.click("#get-started a")
        page.wait_for_selector("#company-form")
        page.fill("#email","hello@example.test")
        shot("desktop")
        page.set_viewport_size({"width":390,"height":844})
        shot("mobile")
        page.click("#connect")
        page.click("#deny")
        page.wait_for_selector("#alert")
        assert "cancelled" in page.locator("#alert").inner_text()
        assert page.locator("#email").input_value()=="hello@example.test"
        assert page.locator("#company").input_value()=="Maple Trading"
        page.click("#connect")
        page.click("#allow")
        page.wait_for_selector("#account-form")
        assert page.locator("#verified-email").inner_text()=="hello@example.test"
        page.set_viewport_size({"width":320,"height":680})
        shot("verify-small")
        page.set_viewport_size({"width":390,"height":844})
        shot("verify")
        page.reload()
        page.wait_for_selector("#account-form")
        page.fill("#password","sample-company-password")
        page.click("#finish")
        assert page.locator("#account-form").is_visible()
        page.check("#consent")
        page.click("#finish")
        page.wait_for_selector("#ready")
        shot("success")
        assert page.request.get(origin+"/api/me").json()["role"]=="owner"
        info=page.request.get(origin+"/api/workspaces").json()
        assert len(info["companies"])==len(info["members"])==info["connected"]==1
        assert info["companies"][0]["name"]=="Maple Trading" and not info["can_create"]
        assert page.request.get(origin+"/api/prices").json()==[]
        assert page.request.get(origin+"/api/drafts").json()==[]
        page.click("#ready .primary")
        page.wait_for_url(origin+"/inbox")
        assert page.request.post(origin+"/api/logout").ok
        page.goto(origin+"/login")
        page.fill("#email","hello@example.test")
        page.fill("#password","sample-company-password")
        page.click("#go")
        page.wait_for_url(origin+"/inbox")
        assert page.request.get(origin+"/api/workspaces").json()["connected"]==1
        assert not errors, errors
        browser.close()
        print("PASS: signup from login, cancellation, consent, refresh, mobile form, owner-only company, empty inbox, persistent login")
        print(output)


if __name__=="__main__":
    run_demo(verify,signup=True)
