from playwright.sync_api import sync_playwright
import json
import tempfile
from pathlib import Path
ARTIFACTS=Path(tempfile.gettempdir())/'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1366,'height':901})
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:8765/#deal-2')
    page.locator('#focus-view').click()
    page.wait_for_timeout(600)
    card=page.locator('#talk-scroll').bounding_box()
    assert card['width']==700 and card['height']<=540
    assert page.locator('#title').evaluate('(node)=>getComputedStyle(node).fontWeight')=='500'
    page.screenshot(path=str(ARTIFACTS/'lighter-focus.png'))
    page.locator('#main').click()
    compact=page.locator('#raw').bounding_box()['height']
    page.locator('#expand-reply-editor').click()
    assert page.locator('#reply-editor-dialog').is_visible()
    assert page.locator('#raw').bounding_box()['height']>compact+150
    page.locator('#raw').fill('Edited in the expanded reply area.\nThe draft must survive collapsing and saving.')
    page.screenshot(path=str(ARTIFACTS/'expanded-editor.png'))
    page.get_by_role('button',name='Collapse editor',exact=True).click()
    assert not page.locator('#reply-editor-dialog').is_visible()
    assert 'Edited in the expanded' in page.locator('#raw').inner_text()
    page.locator('#expand-reply-editor').click()
    page.keyboard.press('Escape')
    assert page.url.endswith('#deal-2')
    assert not page.locator('#reply-editor-dialog').is_visible()
    page.locator('#expand-reply-editor').click()
    page.locator('#main').click()
    assert not page.locator('#reply-editor-dialog').is_visible()
    assert 'Edited in the expanded' in page.locator('#reply').inner_text()
    page.reload()
    page.locator('#reply').wait_for()
    assert 'Edited in the expanded' in page.locator('#reply').inner_text()
    page.locator('#desk-view').click()
    page.locator('#main').click()
    page.locator('#expand-reply-editor').click()
    assert page.locator('#reply-editor-dialog').is_visible()
    page.locator('#main').click()
    page.locator('#focus-view').click()
    page.set_viewport_size({'width':390,'height':844})
    page.locator('#main').click()
    page.locator('#expand-reply-editor').click()
    assert page.locator('#raw').bounding_box()['height']>350
    assert page.locator('#reply-editor-dialog').bounding_box()['width']<=390
    page.screenshot(path=str(ARTIFACTS/'mobile-expanded-editor.png'))
    page.locator('#main').click()
    assert not page.locator('#reply-editor-dialog').is_visible()
    assert page.locator('.stack-previews').bounding_box()['y']+page.locator('.stack-previews').bounding_box()['height']<844
    assert not errors,errors
    print(json.dumps({'errors':errors,'card':'700px wide, max 540px high','checks':'lighter typography, editor expands/collapses, Escape, Done, reload preservation, Desk, mobile editor and visible stack'}))
    browser.close()
