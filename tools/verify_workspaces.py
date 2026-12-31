"""Start the isolated workspace demo on a random port and drive its real UI."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


SERVER = """
import sys,threading,uvicorn
from workspace_preview import build
demo=build(sys.argv[1])
server=uvicorn.Server(uvicorn.Config(demo,host='127.0.0.1',port=int(sys.argv[2]),lifespan='off',log_level='error'))
def finish():
    sys.stdin.readline()
    server.should_exit=True
threading.Thread(target=finish,daemon=True).start()
server.run()
"""


def verify(origin):
    output = Path(tempfile.gettempdir()) / "tradeai-review-verification"
    output.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome",args=["--disable-lcd-text"])
        errors = []

        def page_for(width):
            p = browser.new_page(viewport={"width":width,"height":920})
            p.set_default_timeout(6000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.route("**/*", lambda r: r.continue_() if urlparse(r.request.url).netloc == urlparse(origin).netloc else r.abort())
            return p

        page = page_for(1380)
        page.goto(origin+"/login")
        page.fill("#email","owner@example.test")
        page.fill("#password","WorkspaceDemo!")
        page.click("#go")
        page.wait_for_selector("#go-workspaces")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=output/"workspaces-inbox.png")
        assert "Harbor Foods" in page.locator(".breadcrumb").text_content()
        page.goto(origin+"/inbox#deal-1")
        page.wait_for_load_state("networkidle")
        assert page.evaluate("current && current.id === 1")
        page.evaluate("savePreference('notes:1','Harbor private note')")
        page.click("#go-workspaces")
        page.wait_for_selector("#team")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=output/"workspaces-desktop.png",full_page=True)
        for width in (740,390,320):
            page.set_viewport_size({"width":width,"height":840})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if width==390:
                page.screenshot(path=output/"workspaces-mobile.png",full_page=True)
        page.get_by_role("button",name="Switch to Alpine Trading").click()
        page.wait_for_selector('#company:text("Alpine Trading")')
        page.click("#open-desk")
        page.wait_for_selector("#me",state="attached")
        page.wait_for_load_state("networkidle")
        assert page.evaluate("preference('notes:1','')")==""
        assert "Mineral water" in page.locator("body").inner_text()
        assert "Olive oil" not in page.locator("body").inner_text()
        page.goto(origin+"/workspaces")
        page.click("#invite")
        page.fill("#new-invite input[name=email]","team@example.test")
        page.click("#new-invite form .primary")
        page.wait_for_selector("#invite-link")
        link=page.input_value("#invite-link")
        page.click("#link-area .cancel")
        member=page_for(390)
        member.goto(link)
        member.fill("#email","team@example.test")
        member.fill("#password","synthetic-password")
        member.click("#go")
        member.wait_for_url(origin+"/inbox")
        member.goto(origin+"/workspaces")
        member.wait_for_selector("#member-info")
        assert member.locator(".item").count()==1
        assert not member.locator("#create").is_visible()
        assert not member.locator("#team").is_visible()
        page.reload()
        page.locator("#members").get_by_text("team@example.test",exact=True).wait_for()
        page.once("dialog",lambda dialog:dialog.accept())
        page.get_by_role("button",name="Remove").click()
        page.wait_for_selector('#flash:text("Access removed")')
        assert member.request.get(origin+"/api/me").status==401
        page.get_by_role("button",name="Switch to Harbor Foods").click()
        page.wait_for_selector("#create")
        page.click("#create")
        page.fill('#new-space input[name=name]',"Juniper Imports")
        page.fill('#new-space input[name=addresses]',"juniper@example.test")
        page.click("#new-space .primary")
        page.wait_for_selector('#company:text("Juniper Imports")')
        assert page.request.get(origin+"/api/prices").json()==[]
        assert page.request.get(origin+"/api/drafts").json()==[]
        page.click("#invite")
        page.fill("#new-invite input[name=email]","client@example.test")
        page.select_option("#new-invite select","owner")
        page.click("#new-invite form .primary")
        page.wait_for_selector("#invite-link")
        recipient=page_for(390)
        recipient.goto(page.input_value("#invite-link"))
        recipient.fill("#email","client@example.test")
        recipient.fill("#password","customer-password")
        recipient.click("#go")
        recipient.wait_for_url(origin+"/inbox")
        page.reload()
        page.once("dialog",lambda dialog:dialog.accept())
        page.click("#handoff")
        page.wait_for_selector('#company:text("Harbor Foods")')
        assert "Juniper Imports" not in page.locator("#companies").inner_text()
        recipient.goto(origin+"/workspaces")
        recipient.wait_for_selector('#company:text("Juniper Imports")')
        assert "owner@example.test" not in recipient.locator("#members").inner_text()
        print("PASS: client-owner handoff, provisioner loses access")
        assert not errors,errors
        browser.close()
        print("PASS: real login, company switch, isolated notes and emails, invite acceptance, revocation, new empty workspace, mobile fit")
        print(output)


def run_demo(check, *, signup=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    origin="http://127.0.0.1:"+str(port)
    python=os.getenv("WORKSPACE_TEST_PYTHON") or sys.executable
    with tempfile.TemporaryDirectory() as folder:
        script = SERVER.replace("from workspace_preview import", "from signup_preview import") if signup else SERVER
        process=subprocess.Popen([python,"-B","-c",script,folder,str(port)],
                                 cwd=Path(__file__).parent,stdin=subprocess.PIPE)
        try:
            for i in range(120):
                if process.poll() is not None:
                    raise RuntimeError("Demo failed to start")
                try:
                    with urlopen(origin+"/health",timeout=.4) as response:
                        if response.status==200:
                            break
                except OSError:
                    time.sleep(.15)
            check(origin)
        finally:
            process.stdin.close()
            process.wait(timeout=12)


if __name__=="__main__":
    run_demo(verify)
