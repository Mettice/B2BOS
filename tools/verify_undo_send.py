"""Browser checks with a simulated outbox; never submits mail to any provider."""
import copy
import json
import tempfile
import urllib.request
from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect

BASE='http://127.0.0.1:8765'
OUT=Path(tempfile.gettempdir())/'tradeai-review-verification'
seed=json.load(urllib.request.urlopen(BASE+'/api/drafts'))
jobs=[];requests=[]
def moment():return datetime.now(timezone.utc)
def response(job):return dict(job,server_now=moment().isoformat())
def waiting():return [d for d in seed if not any(j['draft_id']==d['id'] and j['status'] in ['queued','sending','sent','uncertain'] for j in jobs)]

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome')
    page=browser.new_page(viewport={'width':1366,'height':1000})
    page.set_default_timeout(7000)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.route('**/api/drafts',lambda r:r.fulfill(json=waiting()))
    page.route('**/api/outbox',lambda r:r.fulfill(json=[response(j)for j in jobs[-1:]]))
    page.route('**/api/drafts/*/send-preview',lambda r:r.fulfill(json={'from_address':'sales@example.test','to_address':'customer@example.test','subject':'Re: Synthetic enquiry','undo_seconds':10,'attachments_supported':False,'format':'Plain text'}))
    def queue(route):
        data=route.request.post_data_json;requests.append(route.request.url)
        existing=next((j for j in jobs if j['request_key']==data['request_key']),None)
        if existing:return route.fulfill(json=response(existing))
        job=dict(id=str(uuid4()),draft_id=2,status='queued',text=data['text'],request_key=data['request_key'],from_address='sales@example.test',to_address='customer@example.test',subject='Re: Synthetic enquiry',problem=None,provider_message_id=None,due_at=(moment()+timedelta(seconds=10)).isoformat(),created_at=moment().isoformat())
        jobs.append(job);route.fulfill(json=response(job))
    page.route('**/api/drafts/*/queue-send',queue)
    def undo(route):
        requests.append(route.request.url);jobs[-1]['status']='cancelled';route.fulfill(json=response(jobs[-1]))
    page.route('**/api/outbox/*/undo',undo)
    def resolve(route):
        requests.append(route.request.url);jobs[-1]['status']='sent'if route.request.post_data_json['outcome']=='sent'else'cancelled';route.fulfill(json=response(jobs[-1]))
    page.route('**/api/outbox/*/resolve',resolve)
    def forbidden(route):
        raise AssertionError('The manual /sent endpoint must not be used by delayed delivery.')
    page.route('**/api/drafts/*/sent',forbidden)
    def start():
        page.goto(BASE+'/#deal-2');page.locator('#approve-send').click()
        page.locator('#send-confirm-dialog').wait_for()
        expect(page.locator('#send-confirm-addresses')).to_contain_text('customer@example.test')
        page.locator('#send-confirm-approve').click()
        page.locator('#send-tray .undo-send').wait_for()
    page.goto(BASE+'/#deal-2')
    page.locator('#desk-view').click()
    page.locator('#approve-send').click()
    assert not jobs
    page.screenshot(path=str(OUT/'desktop-approve-send-review.png'))
    page.locator('#send-confirm-cancel').click();assert not jobs
    start();assert len(jobs)==1 and jobs[-1]['status']=='queued'
    page.screenshot(path=str(OUT/'desktop-undo-countdown.png'))
    page.reload()
    page.locator('#send-tray .undo-send').wait_for()
    page.locator('#send-tray .undo-send').click()
    expect(page.locator('#send-tray')).to_contain_text('Cancelled')
    assert jobs[-1]['status']=='cancelled'
    page.set_viewport_size({'width':390,'height':844})
    start()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert page.locator('#send-tray .undo-send').bounding_box()['height']>=44
    page.screenshot(path=str(OUT/'mobile-undo-countdown.png'))
    jobs[-1]['status']='sending'
    page.evaluate('()=>refreshOutbox()')
    expect(page.locator('#send-tray')).to_contain_text('Undo is no longer available')
    expect(page.locator('#send-tray .undo-send')).to_have_count(0)
    jobs[-1].update(status='uncertain',problem='Synthetic timeout. Check Sent before retrying.')
    page.evaluate('()=>refreshOutbox()')
    page.get_by_role('button',name='I checked: not sent',exact=True).click()
    expect(page.locator('#send-tray')).to_contain_text('Cancelled')
    assert jobs[-1]['status']=='cancelled'
    page.goto(BASE+'/#deal-2')
    page.locator('#approve-send').wait_for()
    page.locator('#main').click()
    page.locator('#raw').fill('Please find the catalog attached.')
    page.locator('#main').click()
    expect(page.locator('#approve-send')).to_be_disabled()
    expect(page.locator('#approve')).to_be_enabled()
    assert not errors,errors
    assert not any(url.endswith('/sent')for url in requests)
    browser.close()
print('Passed review/cancel, delayed local queue, reload and Undo, mobile countdown, sending lock, uncertain resolution and attachment fallback. All delivery simulated; no /sent call.')
