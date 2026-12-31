"""Run with python tools/verify_usage.py. Uses only a temporary loopback demo."""
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from review_preview import Handler, ThreadingHTTPServer, sample_usage


def main():
    output = Path(tempfile.gettempdir()) / "tradeai-review-verification"
    output.mkdir(exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{server.server_port}"
    errors = []
    data = sample_usage()

    def route(request):
        url = urlparse(request.request.url)
        if url.netloc != host:
            errors.append("Unexpected non-local request")
            request.abort()
        elif url.path == "/api/usage":
            request.fulfill(json=data)
        else:
            request.continue_()

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", args=["--disable-lcd-text"])
            page = browser.new_page(viewport={"width": 1366, "height": 980})
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(6000)
            page.route("**/*", route)
            page.goto(f"http://{host}/inbox#deal-1")
            page.wait_for_load_state("networkidle")
            page.wait_for_selector('#go-usage[title*="75%"]', state="attached")
            page.locator("#go-usage").click()
            page.wait_for_selector("#report")
            page.evaluate("document.fonts.ready")
            assert page.locator("#cost").inner_text() == "$5.19"
            page.screenshot(path=output / "usage-desktop.png", full_page=True)
            page.locator('[data-key="drafts"]').click()
            page.locator("#chart button").last.press("ArrowLeft")
            assert "Dec 29" in page.locator("#reading").inner_text()
            page.locator("#back").click()
            page.wait_for_url(f"http://{host}/inbox#deal-1")
            page.wait_for_load_state("networkidle")
            page.evaluate("localStorage.setItem('review:theme','blue')")
            page.goto(f"http://{host}/usage")
            page.wait_for_selector("body.blue #report")
            for width in (1024, 901, 768, 390, 320):
                page.set_viewport_size({"width":width, "height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
                if width == 390:
                    page.screenshot(path=output / "usage-mobile.png", full_page=True)
            page.locator("summary").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            data["neon"].update(paused=True, state="stale")
            data["neon"]["transfer"].update(value=6.26, percent=125.2, level=100)
            page.locator("#refresh").click()
            page.wait_for_selector('#guard:text("Paused")')
            assert "over budget" in page.locator("#remaining").inner_text()
            data["neon"].update(state="unconfigured", paused=False, pause_at=None)
            data["neon"]["transfer"].update(value=None)
            data["neon"]["compute"].update(value=None)
            data["ai"] = []
            page.locator("#refresh").click()
            page.wait_for_selector("#missing")
            assert not page.locator("#meters").is_visible()
            assert "No AI responses" in page.locator("#ai-note").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    print("PASS: warning, usage, chart, return to thread, mobile, stale, over-limit and missing counters")
    print(output)


if __name__ == "__main__":
    main()
