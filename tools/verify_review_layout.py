import json
import tempfile
from pathlib import Path
ARTIFACTS=Path(tempfile.gettempdir())/'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)
import urllib.request
from playwright.sync_api import sync_playwright

drafts=json.load(urllib.request.urlopen('http://127.0.0.1:8765/api/drafts'))
long=drafts[0]
long['subject']='WHOLESALE SUPPLY REQUEST FOR SPARKLING WATER, SOFT DRINKS AND GROCERY PRODUCTS FOR MULTIPLE STORES'
long['customer_wants']='Per-pallet prices for sparkling water, cola, cherry cola, orange drinks and other grocery products in several sizes for a new wholesale supply arrangement. Exact quantities will be confirmed after reviewing prices.'
names=['Sparkling mineral water 500 ml glass bottles','Classic cola 500 ml bottles','Cherry cola 500 ml bottles','Orange drink 500 ml bottles','Assorted energy drinks 250 ml cans','Grocery product assortment']
long['deal_note'][0]['customer']['values']=names
long['deal_note'][1]['customer']['values']=['Prices per pallet; mixed product sizes and packing configurations','Please confirm quantities after reviewing the offer']
long['draft']='Hello,\n\nThank you for your enquiry. Our price for sparkling water is EUR [PRICE: Sparkling mineral water 500 ml] per pallet.\n\nWe will confirm quantities, packing, freight and delivery before issuing a formal offer.\n\nBest regards,\nAlex'

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1213,'height':901})
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.route('**/api/drafts',lambda route:route.fulfill(json=drafts))
    page.goto('http://127.0.0.1:8765/#deal-1')
    page.locator('#focus-view').click()
    page.locator('#theme-choice').select_option('blue')
    page.wait_for_timeout(350)
    measurements=[]
    for width,height in [(1213,901),(1366,768),(1500,1000),(889,615),(390,844)]:
        page.set_viewport_size({'width':width,'height':height})
        m=page.evaluate('''() => {const card=document.getElementById('talk-scroll').getBoundingClientRect(),reply=document.getElementById('reply'),action=document.querySelector('.act').getBoundingClientRect(),stack=document.querySelector('.stack-previews').getBoundingClientRect();return {width:innerWidth,height:innerHeight,cardWidth:card.width,replyHeight:reply.clientHeight,actionBottom:action.bottom,cardBottom:card.bottom,stackBottom:stack.bottom,headerHeight:document.getElementById('title').clientHeight};}''')
        assert abs(page.locator('#talk-scroll').bounding_box()['x']+m['cardWidth']/2-width/2)<2
        assert m['cardWidth']<=760
        assert m['replyHeight']>=58,m
        assert m['actionBottom']<=m['cardBottom'] and m['stackBottom']<=height-10,m
        assert m['headerHeight']<=32,m
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        measurements.append(m)
        if width==1213:page.screenshot(path=str(ARTIFACTS/'planned-long-desktop.png'))
        if width==889:page.screenshot(path=str(ARTIFACTS/'planned-long-compact.png'))
        if width==390:page.screenshot(path=str(ARTIFACTS/'planned-long-mobile.png'))
    page.locator('.request-details-trigger').click()
    assert page.locator('#request-details-dialog').is_visible()
    full=page.locator('.request-details-body').inner_text()
    assert long['subject'] in full and all(name in full for name in names)
    page.get_by_role('button',name='Close request details',exact=True).click()
    page.locator('#main').click()
    page.locator('#raw').fill('Edited long request draft.\nEvery line remains editable.')
    page.locator('#main').click()
    assert 'Edited long request draft.' in page.locator('#reply').inner_text()
    page.locator('.focus-product a').click()
    page.locator('#return-to-email').click()
    assert 'Edited long request draft.' in page.locator('#reply').inner_text()
    # Long replies scroll separately; they cannot displace the footer or previews.
    page.evaluate("() => {setText(Array.from({length:35},(_,i)=>'Synthetic reply paragraph '+(i+1)).join('\\n\\n'));}")
    assert page.locator('#reply').evaluate('(node)=>node.scrollHeight>node.clientHeight')
    assert page.locator('.act').bounding_box()['y']+page.locator('.act').bounding_box()['height']<=page.locator('#talk-scroll').bounding_box()['y']+page.locator('#talk-scroll').bounding_box()['height']
    page.set_viewport_size({'width':1213,'height':901})
    page.locator('.stack-previews button[data-draft-id="4"]').click()
    page.wait_for_timeout(300)
    page.screenshot(path=str(ARTIFACTS/'planned-short-desktop.png'))
    assert not errors,errors
    print(json.dumps({'javascript_errors':errors,'measurements':measurements,'checks':'long real-world proportions, bounded metadata, full details accessible, fixed footer, 3 previews visible, edit/price return, independently scrolling long reply'}))
    browser.close()
