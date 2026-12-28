import json
import tempfile
from pathlib import Path
ARTIFACTS=Path(tempfile.gettempdir())/'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1366,'height':901})
    page.set_default_timeout(7000)
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:8765/#deal-2')
    toggle=page.locator('#toggle-navigation')
    assert toggle.get_attribute('aria-expanded')=='true'
    start=page.locator('.hold').bounding_box()['x']
    toggle.click();page.wait_for_timeout(300)
    assert toggle.get_attribute('aria-label')=='Show navigation'
    assert page.locator('.side').evaluate('(node)=>node.inert')
    assert page.locator('.hold').bounding_box()['x']<start
    assert page.locator('.side').is_hidden()
    page.screenshot(path=str(ARTIFACTS/'desk-navigation-closed.png'))
    page.reload();toggle.wait_for();page.wait_for_timeout(300)
    assert toggle.get_attribute('aria-expanded')=='false'
    toggle.click();page.wait_for_timeout(300)
    assert toggle.get_attribute('aria-label')=='Hide navigation'
    assert not page.locator('.side').evaluate('(node)=>node.inert')
    assert page.locator('.hold').bounding_box()['x']==start
    page.screenshot(path=str(ARTIFACTS/'desk-navigation-open.png'))
    page.keyboard.press('Alt+n');page.wait_for_timeout(300)
    assert toggle.get_attribute('aria-expanded')=='false'
    page.keyboard.press('Alt+n');page.wait_for_timeout(300)
    assert toggle.get_attribute('aria-expanded')=='true'
    page.locator('#focus-view').click()
    toggle.click();page.wait_for_timeout(300)
    assert page.locator('.side').bounding_box()['x']==0
    toggle.click();page.wait_for_timeout(300)
    assert page.locator('.side').bounding_box()['x']<0
    page.locator('#desk-view').click()
    page.set_viewport_size({'width':390,'height':844})
    toggle.click();page.wait_for_timeout(300)
    assert page.locator('.side').bounding_box()['x']==0
    toggle.click();page.wait_for_timeout(300)
    assert page.locator('.side').bounding_box()['x']<0
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    print(json.dumps({'errors':errors,'checks':'desktop hide/show, reclaimed page width, persisted reload, Alt+N, Focus overlay, mobile drawer'}))
    browser.close()
