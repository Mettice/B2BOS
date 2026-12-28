import json
import tempfile
from pathlib import Path
ARTIFACTS=Path(tempfile.gettempdir())/'tradeai-review-verification'
ARTIFACTS.mkdir(exist_ok=True)
import copy
import urllib.request
from playwright.sync_api import sync_playwright

def tiny_pdf():
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 240] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    stream=b'BT /F1 18 Tf 40 170 Td (Synthetic product specification) Tj ET'
    objects.append(b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream')
    output=b'%PDF-1.4\n';offsets=[]
    for number,obj in enumerate(objects,1):offsets.append(len(output));output+=f'{number} 0 obj\n'.encode()+obj+b'\nendobj\n'
    xref=len(output);output+=f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode()
    for offset in offsets:output+=f'{offset:010} 00000 n \n'.encode()
    return output+f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()

seed=json.load(urllib.request.urlopen('http://127.0.0.1:8765/api/drafts'))
seed[0]['conversation'][-1]['attachments']=[{'id':900,'name':'incoming-specification.pdf','size':700,'from_scan':False,'problem':None}]
product={'id':501,'category':'Oil','name':'Sunflower oil 1 L','units_per_case':12,'cases_per_pallet':80,'unit_price':1.25,'updated_at':'2026-12-27 10:00:00','prices':{'unit':'1.25','case':'15.00','pallet':'1200.00'}}
pdf=tiny_pdf()
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1366,'height':1000})
    page.set_default_timeout(7000)
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.route('**/api/drafts',lambda route:route.fulfill(json=seed))
    def price_matches(route):
        names=route.request.post_data_json['texts']
        route.fulfill(json=[{'sure':True,'products':[copy.deepcopy(product)]} if 'sunflower' in name.lower() else {'sure':False,'products':[]} for name in names])
    page.route('**/api/prices/match',price_matches)
    page.route('**/api/attachments/900/file',lambda route:route.fulfill(body=pdf,content_type='application/octet-stream'))
    page.route('**/api/drafts/1/chat',lambda route:route.fulfill(json={'answer':'Updated the wording and kept the quote price.','reply':'Hello,\n\nWe can quote EUR 1.40 per bottle, EXW. Please confirm freight and delivery.\n\nBest regards,\nAlex','warnings':[]}))
    page.goto('http://127.0.0.1:8765/#deal-1')
    page.locator('#focus-view').click()
    page.get_by_role('button',name='Edit price',exact=True).wait_for()
    assert 'EUR 1.25 / unit' in page.locator('#current-list-price-summary').inner_text()
    assert 'From current price list' in page.locator('#current-list-price-summary').inner_text()
    page.get_by_role('button',name='Edit price',exact=True).click()
    page.get_by_label('Quote price for Sunflower oil 1 L',exact=True).fill('1.40')
    assert 'Custom quote' in page.locator('.quote-price-source').inner_text()
    page.get_by_role('button',name='Use in reply',exact=True).click()
    assert page.locator('#reply .blank').input_value()=='1.40'
    assert 'EUR EUR' not in page.evaluate('finalText()')
    page.locator('#quote-price-dialog').get_by_role('button',name='Close',exact=True).click()
    assert product['prices']['unit']=='1.25'
    with page.expect_file_chooser() as chooser:
        page.locator('#add-reply-attachment').click()
    chooser.value.set_files({'name':'outgoing-specification.pdf','mimeType':'application/pdf','buffer':pdf})
    page.get_by_role('button',name='View PDF outgoing-specification.pdf',exact=True).wait_for()
    page.wait_for_timeout(500)
    page.screenshot(path=str(ARTIFACTS/'files-prices-focus.png'))
    page.get_by_role('button',name='View PDF outgoing-specification.pdf',exact=True).click()
    page.locator('#pdf-preview-dialog').wait_for()
    assert page.locator('#pdf-preview-dialog iframe').get_attribute('src').startswith('blob:')
    page.wait_for_timeout(500)
    page.screenshot(path=str(ARTIFACTS/'pdf-preview.png'))
    page.locator('#pdf-preview-dialog').get_by_role('button',name='Close',exact=True).click()
    page.locator('.stack-previews button[data-draft-id="2"]').click()
    assert page.locator('#reply-files-strip').is_hidden()
    page.locator('.stack-previews button[data-draft-id="1"]').click()
    page.get_by_role('button',name='View PDF outgoing-specification.pdf',exact=True).wait_for()
    page.reload()
    page.get_by_role('button',name='View PDF outgoing-specification.pdf',exact=True).wait_for()
    assert page.locator('#reply .blank').input_value()=='1.40'
    assert 'Custom quote' in page.locator('#current-list-price-summary').inner_text()
    page.get_by_role('button',name='View conversation',exact=True).click()
    page.get_by_role('button',name='View PDF incoming-specification.pdf',exact=True).click()
    page.locator('#pdf-preview-dialog').wait_for()
    page.locator('#pdf-preview-dialog').get_by_role('button',name='Close',exact=True).click()
    page.get_by_role('button',name='Hide conversation',exact=True).click()
    page.get_by_role('button',name='Edit price',exact=True).click()
    page.get_by_role('button',name='Ask chat to apply',exact=True).click()
    assert 'EUR 1.40/unit' in page.locator('#question').input_value()
    page.locator('#ask-go').click()
    page.wait_for_timeout(300)
    page.locator('#thread .say.assistant').filter(has_text='Updated the wording and kept the quote price.').wait_for()
    assert 'EUR 1.40 per bottle' in page.locator('#reply').inner_text()
    assert page.locator('.chat-panel #thread').evaluate('(node)=>getComputedStyle(node).fontSize')=='13px'
    page.screenshot(path=str(ARTIFACTS/'files-prices-chat.png'))
    page.locator('#chat-close').click()
    page.locator('a[href="#prices"]').filter(has_text='View price list').click()
    product['prices']['unit']='1.55';product['updated_at']='2026-12-28 10:00:00'
    page.locator('#return-to-email').click()
    page.get_by_role('button',name='Edit price',exact=True).wait_for()
    assert 'Custom quote' in page.locator('#current-list-price-summary').inner_text()
    assert '1.55' in page.locator('#current-list-price-summary small').inner_text()
    page.set_viewport_size({'width':390,'height':844})
    page.screenshot(path=str(ARTIFACTS/'files-prices-mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.get_by_role('button',name='View PDF outgoing-specification.pdf',exact=True).click()
    page.locator('#pdf-preview-dialog').wait_for()
    assert page.locator('#pdf-preview-dialog').bounding_box()['width']<=390
    page.locator('#pdf-preview-dialog').get_by_role('button',name='Close',exact=True).click()
    page.get_by_role('button',name='Remove attachment outgoing-specification.pdf',exact=True).click()
    page.locator('#reply-files-strip').wait_for(state='hidden')
    page.reload()
    page.locator('#reply').wait_for()
    assert page.locator('#reply-files-strip').is_hidden()
    assert page.locator('.preview-row-subject').count()==len(seed)-1
    assert page.locator('.preview-row-important').count()==len(seed)-1
    pallet_page=browser.new_page(viewport={'width':1366,'height':901})
    pallet=copy.deepcopy(seed[0]);pallet['id']=171;pallet['thread_id']='pallet-test';pallet['draft']='Our price is EUR [PRICE: Sunflower oil 1 L] per pallet.'
    pallet_page.route('**/api/drafts',lambda route:route.fulfill(json=[pallet]))
    pallet_page.route('**/api/prices/match',price_matches)
    pallet_page.goto('http://127.0.0.1:8765/#deal-171');pallet_page.locator('#focus-view').click()
    pallet_page.get_by_role('button',name='Edit price',exact=True).wait_for()
    assert '1200.00 / pallet' in pallet_page.locator('#current-list-price-summary').inner_text()
    pallet_page.get_by_role('button',name='Edit price',exact=True).click()
    assert pallet_page.get_by_label('Price basis for Sunflower oil 1 L',exact=True).input_value()=='pallet'
    pallet_page.get_by_role('button',name='Use in reply',exact=True).click()
    assert 'EUR EUR' not in pallet_page.evaluate('finalText()')
    pallet_page.close()
    assert not errors,errors
    print(json.dumps({'errors':errors,'checks':'current price provenance and updates, custom editable quote, correct currency and units, no master-list edits, local PDF files persist per email, incoming/outgoing PDF viewer, chat rewrites preserve quote, smaller chat font, rich queue rows, mobile and removal'}))
    browser.close()
