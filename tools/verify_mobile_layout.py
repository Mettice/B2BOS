"""Synthetic browser checks; no mailbox, database or model calls."""
import json
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

artifacts = Path(tempfile.gettempdir()) / 'tradeai-review-verification'
artifacts.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome')
    page = browser.new_page(viewport={'width':390,'height':844}, is_mobile=True, has_touch=True)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto('http://127.0.0.1:8765/#answer')
    page.locator('#desk-view').click()
    for width in [320,390,430]:
        page.set_viewport_size({'width':width,'height':844})
        page.wait_for_timeout(150)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
        assert page.locator('#toggle-navigation').bounding_box()['height'] >= 44
    page.set_viewport_size({'width':390,'height':844})
    page.screenshot(path=str(artifacts/'mobile-inbox-readable.png'), full_page=True)
    page.goto('http://127.0.0.1:8765/#deal-1')
    page.locator('#approve').wait_for()
    assert page.locator('#reply .line').first.evaluate('(n)=>parseFloat(getComputedStyle(n).fontSize)') >= 15
    page.locator('#approve').scroll_into_view_if_needed()
    page.screenshot(path=str(artifacts/'mobile-reply-readable.png'))
    page.locator('#focus-view').click()
    page.locator('.stack-previews button').first.click()
    assert page.locator('#reply').bounding_box()['height'] > 100
    assert page.locator('#approve').bounding_box()['height'] >= 44
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(artifacts/'mobile-focus-readable.png'),full_page=True)
    page.route('**/api/drafts', lambda r:r.fulfill(json=[]))
    page.route('**/api/status',lambda r:r.fulfill(json={'app_name':'Synthetic test','connected':True,'checking':True,'without_draft':3,'work':{'emails':81}}))
    page.goto('http://127.0.0.1:8765/#answer')
    page.locator('#desk-view').click()
    page.locator('.briefing-copy').filter(has_text='processing').wait_for()
    assert page.locator('.metric').first.inner_text() == '81\nEmails imported'
    assert 'Pending drafts' in page.locator('.daily-briefing').inner_text()
    page.screenshot(path=str(artifacts/'mobile-processing-metrics.png'),full_page=True)
    page.set_viewport_size({'width':1366,'height':900})
    page.screenshot(path=str(artifacts/'desktop-processing-metrics.png'))
    assert not errors, errors
    browser.close()
print('Passed mobile widths, touch targets, reply reading, Focus switching and processing metrics.')
print(artifacts)
