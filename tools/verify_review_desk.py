import asyncio
import hashlib
import json
from pathlib import Path
from playwright.async_api import async_playwright

MAIN=Path(__file__).resolve().parents[1]
import tempfile
ARTIFACTS=Path(tempfile.gettempdir())/'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)

async def main():
    async with async_playwright() as p:
        browser=await p.chromium.launch(channel='chrome')
        context=await browser.new_context(viewport={'width':1500,'height':1000},permissions=['clipboard-read','clipboard-write'])
        page=await context.new_page()
        errors=[]
        page.on('pageerror',lambda error: errors.append(str(error)))
        price_release=asyncio.Event()
        price_started=asyncio.Event()
        async def delayed_prices(route):
            price_started.set()
            await price_release.wait()
            await route.fulfill(json=[{'sure':False,'products':[]} for _ in route.request.post_data_json['texts']])
        await page.route('**/api/prices/match',delayed_prices)
        response=await page.goto('http://127.0.0.1:8765/#deal-1')
        assert await response.body()==(MAIN/'backend/app/static/inbox.html').read_bytes()
        await page.locator('#reply .blank').wait_for()
        await price_started.wait()
        await page.locator('#focus-view').click()
        await page.locator('#reply .blank').fill('1.37')

        # Inspect state in the click's own JavaScript task, without waiting for hashchange.
        async def select(number):
            state=await page.evaluate('''id => {document.querySelector(`.stack-previews button[data-draft-id="${id}"]`).click();return {current:current.id,work:w.id,title:document.getElementById('title').textContent,hash:location.hash};}''',number)
            assert state['current']==number and state['work']==number and state['hash']==f'#deal-{number}',state
            return state
        await select(3)
        await select(2)
        await page.locator('#main').click()
        await page.locator('#raw').fill('Saved Marta draft before switching away.')
        await select(4)
        await select(1)
        assert await page.locator('#reply .blank').input_value()=='1.37'
        await page.locator('#review-later').click()
        assert await page.evaluate('current.id')==2
        assert 'Saved Marta draft' in await page.locator('#reply').inner_text()
        badge=page.locator('.stack-previews button[data-draft-id="1"] .later-badge')
        assert await badge.count()==1 and await badge.locator('svg').count()==1
        await page.locator('#desk-view').click()
        assert await page.locator('.queue-item[data-draft-id="1"] .later-badge').count()==1
        await page.wait_for_timeout(350)
        await page.screenshot(path=str(ARTIFACTS/'main-desk-later.png'))
        await page.locator('#main').click()
        await page.locator('#raw').fill('Marta editing while an earlier price response finishes.')
        price_release.set()
        await page.wait_for_timeout(250)
        assert await page.evaluate('current.id')==2
        assert 'Marta editing while' in await page.locator('#raw').inner_text()
        await page.locator('#main').click()
        await page.reload()
        await page.locator('.queue-item[data-draft-id="1"]').wait_for()
        assert await page.locator('.queue-item[data-draft-id="1"] .later-badge').count()==1
        assert 'Marta editing while' in await page.locator('#reply').inner_text()

        # A late assistant response may update its own saved draft, never the active card.
        chat_release=asyncio.Event()
        chat_started=asyncio.Event()
        async def delayed_chat(route):
            chat_started.set()
            await chat_release.wait()
            await route.fulfill(json={'answer':'Synthetic test response for Marta.','reply':'ASYNC MARTA REPLY ONLY','warnings':[]})
        await page.route('**/api/drafts/2/chat',delayed_chat)
        await page.locator('#focus-view').click()
        await page.locator('#chat-launch').click()
        await page.locator('#question').fill('Synthetic test: revise this draft.')
        await page.locator('#ask-go').click()
        await chat_started.wait()
        await page.locator('#chat-close').click()
        await select(4)
        before=await page.locator('#reply').inner_text()
        chat_release.set()
        for _ in range(50):
            if await page.evaluate("JSON.parse(localStorage.getItem('draft:2')).text==='ASYNC MARTA REPLY ONLY'"): break
            await asyncio.sleep(.02)
        else: raise AssertionError('The delayed chat response did not save its own draft')
        assert await page.locator('#reply').inner_text()==before
        await select(2)
        assert 'ASYNC MARTA REPLY ONLY' in await page.locator('#reply').inner_text()

        # Clipboard completion belongs to the draft that initiated it.
        await page.evaluate("Object.defineProperty(navigator.clipboard,'write',{value:()=>new Promise(resolve=>{window.releaseCopy=resolve})})")
        await page.locator('#approve').click()
        await select(4)
        await page.evaluate('window.releaseCopy()')
        await page.wait_for_timeout(100)
        assert await page.locator('#approve').inner_text()=='Approve & Copy'

        await page.locator('#review-note').fill('□ Verify freight\n□ Return to deferred quote')
        await page.locator('#title').click()
        await page.evaluate("document.getElementById('toast').hidden=true")
        await page.screenshot(path=str(ARTIFACTS/'main-focus-later.png'))
        await select(1)
        assert await page.locator('#review-later').inner_text()=='Return to queue'
        assert await page.locator('.focus-top .later-badge').count()==1
        assert await page.locator('#reply .blank').input_value()=='1.37'
        await page.locator('#review-later').click()
        assert await page.locator('#review-later').inner_text()=='Later'
        assert await page.locator('.focus-top .later-badge').count()==0
        await page.reload()
        await page.locator('#review-later').wait_for()
        assert await page.locator('#review-later').inner_text()=='Later'

        # Defer again and verify the full inbox and a touch browser using persisted state.
        await page.locator('#review-later').click()
        await page.goto('http://127.0.0.1:8765/#answer')
        await page.locator('#inbox-page .r.has-later').wait_for()
        assert await page.locator('#inbox-page .r.has-later .later-badge').count()==1
        storage=await context.storage_state()
        mobile=await browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True,storage_state=storage)
        phone=await mobile.new_page()
        phone.on('pageerror',lambda error: errors.append(str(error)))
        await phone.goto('http://127.0.0.1:8765/#deal-3')
        await phone.locator('.stack-previews button[data-draft-id="1"]').wait_for()
        await phone.locator('.stack-previews button[data-draft-id="1"]').tap()
        assert await phone.evaluate('current.id')==1
        assert await phone.locator('#review-later').inner_text()=='Return to queue'
        await phone.locator('#deal-page').evaluate('(node)=>node.scrollTop=node.scrollHeight')
        await phone.screenshot(path=str(ARTIFACTS/'main-mobile-later.png'))
        assert await phone.evaluate('document.documentElement.scrollWidth<=innerWidth')
        await phone.locator('#review-later').tap()
        await phone.reload()
        await phone.locator('#review-later').wait_for()
        assert await phone.locator('#review-later').inner_text()=='Later'
        assert not errors,errors
        print(json.dumps({'main_html_sha256':hashlib.sha256((MAIN/'backend/app/static/inbox.html').read_bytes()).hexdigest(),'errors':errors,'checks':['synchronous lower-stack selection','raw edits and price inputs preserved','defer/reload/clock markers/return','Desk queue and full inbox labels','delayed price/chat/clipboard isolation','mobile touch and persistence','actual main project HTML served by sample']}))
        await browser.close()

asyncio.run(main())

