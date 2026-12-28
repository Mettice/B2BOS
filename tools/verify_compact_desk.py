import json
import tempfile
from pathlib import Path
ARTIFACTS=Path(tempfile.gettempdir())/'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)
import urllib.request
from playwright.sync_api import sync_playwright

drafts=json.load(urllib.request.urlopen('http://127.0.0.1:8765/api/drafts'))
drafts[0]['subject']='WHOLESALE SUPPLY REQUEST FOR SPARKLING WATER, SOFT DRINKS AND GROCERY PRODUCTS FOR MULTIPLE STORES'
drafts[0]['conversation'][-1]['body']='Hello,\n\n'+('Please confirm prices, quantities, packing, and delivery for the requested products.\n\n'*12)+'Best regards,\nCustomer'
drafts[0]['draft']='Hello,\n\n'+('We will review your requirements and confirm product availability and delivery.\n\n'*10)+'Best regards,\nAlex'
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1644,'height':931})
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.route('**/api/drafts',lambda route:route.fulfill(json=drafts))
    page.goto('http://127.0.0.1:8765/#deal-1')
    page.locator('#desk-view').click()
    page.wait_for_timeout(500)
    measurements=[]
    for width,height in [(1644,931),(1366,901),(1100,850),(966,847),(390,844)]:
        page.set_viewport_size({'width':width,'height':height})
        copy=page.locator('.briefing-copy').bounding_box()
        metrics=page.locator('.metric').all()
        boxes=[metric.bounding_box() for metric in metrics]
        header=page.locator('.workspace-heading').bounding_box()
        if width>900:
            assert all(abs(box['y']-copy['y'])<2 for box in boxes)
            assert header['height']<=100
            assert page.locator('#deal-page').bounding_box()['y']<=165
        elif width<=650:
            assert header['height']<=165
        assert page.locator('#title .subject-text').evaluate('(node)=>node.clientHeight')<=56
        assert page.locator('.queue-item p').first.evaluate('(node)=>node.clientHeight')<=34
        assert page.locator('#reply').evaluate('(node)=>node.scrollHeight>node.clientHeight')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        if width>950:
            assert len({round(box['y']) for box in boxes})==1
            action=page.locator('#approve').bounding_box()
            aside=page.locator('#deal-page>aside').bounding_box()
            assert action['y']+action['height']<=aside['y']+aside['height'],(width,action,aside)
        measurements.append({'width':width,'body_font':page.evaluate('getComputedStyle(document.body).fontSize'),'reply_font':page.locator('#reply .line').first.evaluate('(node)=>getComputedStyle(node).fontSize')})
        if width==1644:page.screenshot(path=str(ARTIFACTS/'compact-desk-wide.png'))
        if width==966:page.screenshot(path=str(ARTIFACTS/'compact-desk-reference.png'))
        if width==390:page.screenshot(path=str(ARTIFACTS/'compact-desk-mobile.png'))
    page.set_viewport_size({'width':1366,'height':901})
    page.locator('#main').click()
    page.locator('#expand-reply-editor').click()
    assert page.locator('#raw').bounding_box()['height']>350
    page.locator('#main').click()
    assert not page.locator('#reply-editor-dialog').is_visible()
    assert not errors,errors
    print(json.dumps({'errors':errors,'measurements':measurements,'checks':'briefing and compact metrics beside title; higher message panes, bounded long subjects, smaller queue/mail/reply text, reply scrolling, visible actions, editor expansion, mobile'}))
    browser.close()
