import json
import tempfile
from pathlib import Path
ARTIFACTS=Path(tempfile.gettempdir())/'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)
import copy
import urllib.request
from playwright.sync_api import sync_playwright

seed=json.load(urllib.request.urlopen('http://127.0.0.1:8765/api/drafts'))[:4]
drafts=[]
for index in range(19):
    draft=copy.deepcopy(seed[index%4])
    draft.update(id=101+index,thread_id='synthetic-'+str(index),contact=f'sales@customer-{index+1:02}.test',subject='Price request '+str(index+1),customer_wants='Please confirm the price for this synthetic request.')
    drafts.append(draft)

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1366,'height':901})
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.route('**/api/drafts',lambda route:route.fulfill(json=drafts))
    page.goto('http://127.0.0.1:8765/#deal-101')
    page.locator('#focus-view').click()
    page.wait_for_timeout(600)
    assert page.locator('.stack-previews button').count()==18
    assert page.locator('.stack-previews').evaluate('(node)=>node.scrollHeight>node.clientHeight')
    page.locator('.stack-previews').hover()
    page.mouse.wheel(0,500)
    page.wait_for_timeout(150)
    assert page.locator('.stack-previews').evaluate('(node)=>node.scrollTop')>0
    last=page.locator('.stack-previews button[data-draft-id="119"]')
    expected=last.get_attribute('data-card-color')
    last.click()
    assert page.evaluate('current.id')==119
    assert page.locator('#talk-scroll').get_attribute('data-card-color')==expected
    page.wait_for_timeout(300)
    page.screenshot(path=str(ARTIFACTS/'full-queue-desktop.png'))
    page.locator('.stack-previews').focus()
    page.keyboard.press('End')
    assert page.locator('.stack-previews button').last.evaluate('(node)=>node===document.activeElement')
    page.keyboard.press('Enter')
    assert page.evaluate('current.id')==118
    page.reload()
    page.locator('.stack-previews button').first.wait_for()
    assert page.locator('.stack-previews button').count()==18
    page.set_viewport_size({'width':390,'height':844})
    chosen=page.locator('.stack-previews button[data-draft-id="110"]')
    expected=chosen.get_attribute('data-card-color')
    chosen.click()
    assert page.evaluate('current.id')==110
    assert page.locator('#talk-scroll').get_attribute('data-card-color')==expected
    page.screenshot(path=str(ARTIFACTS/'full-queue-mobile.png'))
    assert page.locator('.stack-previews').bounding_box()['y']+page.locator('.stack-previews').bounding_box()['height']<=844
    assert not errors,errors
    print(json.dumps({'emails':19,'other_cards':18,'errors':errors,'checks':'wheel scrolling to distant emails, immediate selection, matching saved colors, End/Enter, reload, mobile'}))
    browser.close()
