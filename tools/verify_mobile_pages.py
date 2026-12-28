"""Exercise all app pages using synthetic local responses only."""
import copy
import json
import tempfile
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE='http://127.0.0.1:8765'
OUT=Path(tempfile.gettempdir())/'tradeai-review-verification'
OUT.mkdir(exist_ok=True)
ROOT=Path(__file__).resolve().parents[1]
seed=json.load(urllib.request.urlopen(BASE+'/api/drafts'))
prices=json.load(urllib.request.urlopen(BASE+'/api/prices'))
catalog={'file':{'name':'Synthetic catalog.pdf','pages':2,'uploaded_at':'2026-12-27 10:00:00','unread_pages':[],'empty_pages':[],'left_out':0},'products':[{'id':i,'category':'Food and drink','name':f'Synthetic olive oil extra virgin 1 L · product {i}','details':'12 bottles per case, 80 cases per pallet. Long details that should wrap on a narrow phone.','page':1} for i in range(1,13)],'wanted':[{'name':'Synthetic requested product','contacts':['customer@example.test'],'last_at':'2026-12-27 10:00:00'}],'problem':None,'reading':None}
others=[{'account_id':'demo','thread_id':str(i),'contact':f'person{i}@example.test','subject':f'Long synthetic subject for a mobile conversation number {i}','last_at':'2026-12-27 10:00:00'}for i in range(1,21)]

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
    page.set_default_timeout(7000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    writes=[]
    def api(route):
        path=route.request.url.split(BASE,1)[-1]
        if route.request.method not in ['GET','HEAD']:
            writes.append(path)
            if path.endswith('/chat'):
                return route.fulfill(json={'answer':'Synthetic assistant response. Check all terms before approval.','warnings':[],'reply':None})
            if path=='/api/prices/match':
                names=route.request.post_data_json['texts']
                return route.fulfill(json=[{'sure':True,'products':[prices[0]]}for _ in names])
            if path.startswith('/api/prices/'):
                product=copy.deepcopy(prices[0]);product['prices']['unit']='1.50'
                return route.fulfill(json=product)
            return route.fulfill(status=403,json={'detail':'Synthetic test: write disabled'})
        data={'/api/drafts':seed,'/api/other':others,'/api/deals':[],'/api/handled':[],'/api/prices':prices,'/api/catalog':catalog,'/api/me':{'email':'demo@example.test'},'/api/status':{'app_name':'Synthetic test','connected':True,'without_draft':0,'work':{'emails':81}}}.get(path)
        if path.startswith('/api/threads/'):data=seed[0]['conversation']
        if data is not None:return route.fulfill(json=data)
        return route.fulfill(json={})
    page.route('**/api/**',api)
    def fits(label):
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),label
    def photo(name):page.screenshot(path=str(OUT/name),full_page=True)
    for width,height in [(320,740),(390,844),(430,932),(768,1024),(844,390)]:
        page.set_viewport_size({'width':width,'height':height})
        page.goto(BASE+'/#other')
        page.locator('#desk-view').click()
        page.evaluate("location.hash='other'")
        page.locator('#list .r').first.wait_for()
        fits(('inbox',width))
        page.locator('#list .r').last.scroll_into_view_if_needed()
        assert page.locator('#list .r').last.is_visible()
        page.evaluate('scrollTo(0,0)')
        if width==390:photo('mobile-all-inbox.png')
        for route,selector in [('prices','#price-rows tr'),('catalog','#catalog-rows tr')]:
            page.goto(BASE+'/#'+route)
            page.locator(selector).first.wait_for()
            fits((route,width))
            page.locator(selector).last.scroll_into_view_if_needed()
            if width<=900:
                assert page.locator(selector+' td').first.get_attribute('data-label')
                page.evaluate('scrollTo(0,0)')
            if width==390:photo('mobile-all-'+route+'.png')
        page.locator('#catalog-search').fill('product 11')
        expect(page.locator('#catalog-rows tr')).to_have_count(1)
        page.locator('#catalog-search').fill('')
        page.locator('#catalog-add').click()
        page.locator('#new-name').fill('Synthetic product draft')
        fits(('catalog form',width))
        page.locator('#new-close').click()
    page.set_viewport_size({'width':390,'height':844})
    page.goto(BASE+'/#deal-2')
    page.locator('#focus-view').click()
    page.locator('#main').click()
    page.locator('#expand-reply-editor').click()
    assert page.locator('#raw').bounding_box()['height']>250
    page.locator('#raw').fill('Synthetic mobile edit retained after closing.\n\n'+('Long editable reply for scrolling.\n'*30))
    page.locator('#raw').evaluate('(n)=>n.scrollTop=n.scrollHeight')
    photo('mobile-all-editor.png')
    page.keyboard.press('Escape')
    page.get_by_role('button',name='Edit price',exact=True).first.click()
    page.locator('#quote-price-dialog').wait_for()
    fits('quote dialog')
    page.locator('#quote-price-dialog').get_by_role('button',name='Close',exact=True).click()
    page.locator('#main').click()
    assert 'Synthetic mobile edit' in page.locator('#reply').inner_text()
    page.locator('#chat-launch').click()
    page.get_by_role('button',name='Use list prices',exact=True).click()
    assert 'current reference list prices' in page.locator('#question').input_value()
    page.get_by_role('button',name='Use catalog details',exact=True).click()
    assert 'uploaded catalog' in page.locator('#question').input_value()
    page.locator('#question').fill('Explain the current draft')
    page.locator('#ask-go').click()
    page.get_by_text('Synthetic assistant response.',exact=False).wait_for()
    fits('chat')
    photo('mobile-all-chat.png')
    page.locator('#chat-close').click()
    page.locator('.request-details-trigger').click()
    page.locator('#request-details-dialog').wait_for()
    fits('details dialog')
    page.keyboard.press('Escape')
    page.locator('#toggle-navigation').click()
    page.locator('#go-prices').click()
    page.locator('#price-rows tr').first.wait_for()
    assert not page.locator('#toggle-navigation').get_attribute('aria-expanded')=='true'
    page.locator('#price-search').fill('sunflower')
    expect(page.locator('#price-rows tr')).to_have_count(1)
    page.locator('#price-rows input').first.fill('1.50')
    page.locator('#price-rows input').first.press('Tab')
    page.get_by_text('saved.',exact=False).wait_for()
    login=(ROOT/'backend/app/static/login.html').read_text(encoding='utf-8').replace('{{APP_NAME}}','Synthetic Mail')
    page.route('**/login',lambda r:r.fulfill(body=login,content_type='text/html'))
    for width,height in [(320,740),(390,844),(844,390)]:
        page.set_viewport_size({'width':width,'height':height})
        page.goto(BASE+'/login')
        fits(('login',width))
        page.locator('#password').fill('synthetic-password-never-submitted')
        page.locator('#go').scroll_into_view_if_needed()
        assert page.locator('#go').bounding_box()['height']>=44
        if width==390:photo('mobile-all-login.png')
    assert not errors,errors
    browser.close()
print('Passed all pages at 320/390/430/768 portrait and 844 landscape, scrolling, search, editor, chat, details/quote dialogs, navigation and mocked price edit. No external API calls.')
print(OUT)
