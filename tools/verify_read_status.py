"""Synthetic read-status UI checks; no mailbox writes or model calls."""
import copy
import json
import tempfile
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

BASE='http://127.0.0.1:8765'
OUT=Path(tempfile.gettempdir())/'tradeai-review-verification'
snapshots=json.load(urllib.request.urlopen(BASE+'/api/mailbox'))
messages=snapshots[0]['folders'][0]['messages']
for message,state in zip(messages,['unread','read','unread','read','read','unknown']):message['read_state']=state

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1366,'height':900})
    page.set_default_timeout(7000)
    errors=[];refreshes=[];forbidden=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.route('**/api/mailbox',lambda r:r.fulfill(json=snapshots))
    def refresh(route):
        refreshes.append(route.request.url)
        messages[0]['read_state']='read'
        route.fulfill(json=snapshots)
    page.route('**/api/mailbox/refresh',refresh)
    def prevent(route):
        forbidden.append(route.request.url)
        route.fulfill(status=403,json={'detail':'No real sync or read-state writes in tests'})
    page.route('**/sync/run',prevent)
    page.route('**/updatemessage',prevent)
    for width,height in [(1366,900),(390,844),(320,740)]:
        page.set_viewport_size({'width':width,'height':height})
        page.goto(BASE+'/#mail-inbox')
        page.locator('#desk-view').click()
        page.evaluate("location.hash='mail-inbox'")
        page.locator('#mail-filter-all').click()
        expect(page.locator('#list .r')).to_have_count(6)
        expect(page.locator('#mail-filter-unread')).to_have_text('Unread 2')
        expect(page.locator('#mail-filter-read')).to_have_text('Read 3')
        expect(page.locator('#list .r.is-unread')).to_have_count(2)
        expect(page.locator('#list .r[data-read-state=unknown]')).to_contain_text('Read status unavailable')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=str(OUT/f'inbox-read-unread-{width}.png'),full_page=True)
        page.locator('#mail-filter-unread').click()
        expect(page.locator('#list .r')).to_have_count(2)
        expect(page.locator('#tabs a[href="#mail-inbox"] i')).to_have_text('6')
        page.locator('#search').fill('message 3')
        expect(page.locator('#list .r')).to_have_count(1)
        page.locator('#search').fill('')
        page.locator('#list .r').first.click()
        expect(page.locator('#title')).to_contain_text('Unread')
        page.locator('#back').click()
        expect(page.locator('#list .r')).to_have_count(2)
        page.reload()
        expect(page.locator('#mail-filter-unread')).to_have_attribute('aria-pressed','true')
        expect(page.locator('#list .r')).to_have_count(2)
        page.locator('#mail-filter-read').click()
        expect(page.locator('#list .r')).to_have_count(3)
    page.locator('#mail-filter-unread').click()
    page.get_by_role('button',name='Refresh read status',exact=True).click()
    expect(page.locator('#mail-filter-unread')).to_have_text('Unread 1')
    expect(page.locator('#mail-filter-read')).to_have_text('Read 4')
    expect(page.locator('#list .r')).to_have_count(1)
    assert len(refreshes)==1 and forbidden==[]
    assert not errors,errors
    browser.close()
print('Passed desktop/mobile read labels, unread emphasis, filters/counts, scoped search, reader/Back, reload and metadata-only refresh. No read-state writes, sync or AI calls.')
