"""Read-only synthetic folder UI checks. Never contacts Zoho or AI."""
import json
import tempfile
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

BASE='http://127.0.0.1:8765'
OUT=Path(tempfile.gettempdir())/'tradeai-review-verification'
snapshots=json.load(urllib.request.urlopen(BASE+'/api/mailbox'))
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1366,'height':900})
    page.set_default_timeout(7000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    for width,height in [(1366,900),(390,844),(320,740)]:
        page.set_viewport_size({'width':width,'height':height})
        page.goto(BASE+'/#mail-inbox')
        # Mode switches intentionally open the review queue; restore the folder afterwards.
        page.locator('#desk-view').click()
        page.evaluate("location.hash='mail-inbox'")
        for folder in ['inbox','sent','drafts']:
            page.evaluate('(folder)=>location.hash="mail-"+folder',folder)
            expect(page.locator('#list .r')).to_have_count(6)
            expect(page.locator('#list .r').first).to_contain_text('Synthetic '+folder)
            page.locator('#search').fill('message 2')
            expect(page.locator('#list .r')).to_have_count(1)
            page.locator('#search').fill('')
            page.locator('#list .r').first.click()
            page.locator('#latest .body').filter(has_text='This is an invented mailbox message.').wait_for()
            assert page.locator('#draft').is_hidden()
            assert page.locator('#chat-launch').is_hidden()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            if width==390 and folder=='drafts':page.screenshot(path=str(OUT/'mobile-zoho-draft-reader.png'),full_page=True)
            page.locator('#back').click()
            expect(page.locator('#list .r')).to_have_count(6)
            if width in [1366,390] and folder=='sent':page.screenshot(path=str(OUT/f'mailbox-sent-{width}.png'),full_page=True)
        page.goto(BASE+'/#deal-2')
        page.locator('#focus-view').click()
        page.locator('#reply').wait_for()
        assert page.locator('#chat-launch').is_visible()
        page.goto(BASE+'/#mail-drafts')
        page.locator('#list .r').first.click()
        page.locator('#latest .body').filter(has_text='This is an invented mailbox message.').wait_for()
        assert page.locator('#draft').is_hidden()
    snapshots[0]['problem']='Reconnect Zoho to grant folder-read access.'
    page.route('**/api/mailbox',lambda r:r.fulfill(json=snapshots))
    page.goto(BASE+'/#mail-sent')
    page.reload()
    page.locator('#folder-notice').get_by_role('link',name='Reconnect Zoho').wait_for()
    expect(page.locator('#list .r')).to_have_count(6)
    assert not errors,errors
    browser.close()
print('Passed desktop/mobile folder counts, scoped search, message reading, Back, AI separation, Focus and reconnect notice. No mailbox writes.')
