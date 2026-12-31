import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
items=[]
for i,(name,subject,wants) in enumerate([
 ('ahmed.khalil','Sunflower oil · two containers','Quote two containers of sunflower oil, 1 L bottles, delivered to Jebel Ali.'),
 ('marta.kowalska','Olive oil · June delivery','20 pallets of extra virgin olive oil for Milan.'),
 ('samuel.osei','Certificate of origin request','Please confirm the export documentation.'),
 ('linh.tran','Arrange a call · rice supply','Discuss rice supply for next quarter.')],1):
 reply=f'Hi {name.split(".")[0].title()},\n\nThank you for your enquiry. '+('Our price for sunflower oil is EUR [PRICE: Sunflower oil 1 L] per bottle.\n\nWe will confirm freight and delivery before issuing a formal offer.' if i==1 else 'We will prepare the details and confirm availability with our logistics team.\n\nWould you like us to prepare a formal offer?')+'\n\nBest regards,\nAlex'
 items.append(dict(id=i,account_id='demo',thread_id=str(i),contact='sales@'+name.replace('.','-')+'.test',subject=subject,contact_type='buyer',urgency='normal',urgency_reason='',customer_wants=wants,missing_information=['Confirm delivery date'] if i==1 else [],points_to_check=['Check freight to Jebel Ali'] if i==1 else [],warnings=[],draft=reply,deal_note=[dict(name='Products',customer=dict(values=[subject.split(' · ')[0]],more=0),company=None,differs=False,sources=[]),dict(name='Packing',customer=dict(values=['12 bottles / case · 80 cases / pallet'],more=0),company=None,differs=False,sources=[])],fact_count=2,waiting_since='2026-12-27 10:24:00',written_at='2026-12-27 10:25:00',conversation=[dict(email_id=i,message_id=str(i),sender='sales@'+name.replace('.','-')+'.test',recipient='alex@example.com',subject=subject,direction='inbound',received_at='2026-12-27 10:24:00',body=f'Hi Alex,\n\n{wants}\nPlease include freight and lead time.\n\nBest regards,\n{name.replace("."," ").title()}',attachments=[])],follow_up=False))
# Additional invented requests make scrolling the complete queue reviewable.
import copy
for number in range(5,20):
 sample=copy.deepcopy(items[(number-1)%4])
 greeting=f'Customer {number:02}'
 sample.update(id=number,thread_id='sample-'+str(number),contact=f'sales@customer-{number:02}.test',subject=sample['subject']+f' · sample {number:02}')
 sample['draft']='Hi '+greeting+',\n'+sample['draft'].split('\n',1)[1]
 for message in sample['conversation']:
  message.update(email_id=number,message_id=str(number),sender=sample['contact'],subject=sample['subject'],body='Hi Alex,\n\n'+sample['customer_wants']+'\nPlease include freight and lead time.\n\nBest regards,\n'+greeting)
 items.append(sample)

def tiny_pdf():
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>', b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 240] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>', b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    stream = b'BT /F1 18 Tf 40 170 Td (Synthetic product specification) Tj ET'
    objects.append(b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream')
    output = b'%PDF-1.4\n'
    offsets = []
    for (number, obj) in enumerate(objects, 1):
        offsets.append(len(output))
        output += f'{number} 0 obj\n'.encode() + obj + b'\nendobj\n'
    xref = len(output)
    output += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode()
    for offset in offsets:
        output += f'{offset:010} 00000 n \n'.encode()
    return output + f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()
# All prices and the PDF below are invented preview fixtures.
sample_prices=[dict(id=501,category='Oil',name='Sunflower oil 1 L',units_per_case=12,cases_per_pallet=80,unit_price=1.25,updated_at='2026-12-27 10:00:00',prices=dict(unit='1.25',case='15.00',pallet='1200.00')),dict(id=502,category='Oil',name='Extra virgin olive oil 1 L',units_per_case=12,cases_per_pallet=80,unit_price=4.20,updated_at='2026-12-27 10:00:00',prices=dict(unit='4.20',case='50.40',pallet='4032.00'))]
sample_pdf=tiny_pdf()
sample_mailbox=[dict(account_id='demo',problem=None,refreshed_at='2026-12-27 10:25:00',folders=[dict(id=kind,name=kind.title(),type=kind,available=True,complete=True,messages=[dict(message_id=kind+str(i),thread_id='folder-'+kind+str(i),sender='sales@example.test' if kind!='inbox' else 'customer@example.test',recipient='customer@example.test' if kind!='inbox' else 'sales@example.test',subject=f'Synthetic {kind} message {i}',summary='Read-only example from the mailbox folder.',received_at='2026-12-27T10:24:00+00:00')for i in range(1,7)])for kind in ['inbox','sent','drafts']])]
preview_jobs=[]
for folder in sample_mailbox[0]['folders']:
 if folder['type']=='inbox':
  for index,message in enumerate(folder['messages']):message['read_state']='unread' if index%2==0 else 'read'
def preview_outbox():
 for job in preview_jobs:
  if job['status']=='queued' and datetime.fromisoformat(job['due_at'])<=datetime.now(timezone.utc):
   job.update(status='failed',problem='Synthetic preview: delivery is disabled. No email was sent.')
 return [dict(job,server_now=datetime.now(timezone.utc).isoformat())for job in preview_jobs[-3:]]
items[0]['conversation'][-1]['attachments']=[dict(id=900,name='sample-specification.pdf',size=len(sample_pdf),from_scan=False,problem=None)]

def sample_usage():
    imports = [15,22,17,27,24,8,6,18,35,27,31,44,8,12,26,22,29,39,42,18,9,38,33,36,49,32,14,9,45,32]
    days = [dict(day=f"2026-12-{day:02d}", imports=n, classifications=n-3,
                 drafts=n//3, calls=n-3+n//3+2) for day, n in enumerate(imports,1)]
    def task(name, count, tokens, cost):
        return dict(operation=name, calls=count, tokens=tokens, cost_usd=cost, priced=count)
    tasks = [task("draft", sum(d["drafts"] for d in days), 914500, 3.27),
             task("classification", sum(d["classifications"] for d in days), 622100, 1.05),
             task("chat", 42, 168300, .63), task("scan", 18, 71600, .24)]
    stamp = "2026-12-30T14:35:00Z"
    neon = dict(state="ok", checked_at=stamp, resets_at="2027-01-01T00:00:00Z",
                transfer=dict(value=3.84, limit=5, percent=76.8, level=75),
                compute=dict(value=16.5, limit=100, percent=16.5, level=0),
                paused=False, pause_at=90)
    return dict(demo=True, as_of=stamp, database_bytes=128400000, ai=tasks, days=days, neon=neon)


class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def do_GET(self):
  p=self.path.split('?')[0]
  if p=='/api/usage': return self.respond(sample_usage())
  if p=='/api/usage/alerts': return self.respond(sample_usage()['neon'])
  if p=='/api/attachments/900/file':
   self.send_response(200); self.send_header('Content-Type','application/pdf'); self.send_header('Content-Disposition','attachment; filename=sample-specification.pdf'); self.end_headers(); self.wfile.write(sample_pdf); return
  if p=='/api/attachments/900/text': return self.respond({'text':'Synthetic product specification. This is an invented preview file.'})
  if p=='/api/mailbox': return self.respond(sample_mailbox)
  if p=='/api/outbox': return self.respond(preview_outbox())
  if p.startswith('/api/drafts/') and p.endswith('/send-preview'):
   return self.respond(dict(from_address='sales@example.test',to_address='customer@example.test',subject='Re: Synthetic preview enquiry',undo_seconds=10,attachments_supported=False,format='Plain text'))
  if p.startswith('/api/mailbox/demo/'):
   parts=p.split('/');folder=next((f for f in sample_mailbox[0]['folders']if f['id']==parts[-2]),None)
   message=next((m for m in (folder['messages']if folder else [])if m['message_id']==parts[-1]),None)
   if message:return self.respond(dict(message,body='This is an invented mailbox message.\n\nZoho drafts remain separate from AI reply drafts. No mailbox write or send action is performed.'))
   self.send_error(404);return
  if p.startswith('/api/'):

   preview_outbox()
   visible=[d for d in items if not any(j['draft_id']==d['id'] and j['status']=='queued'for j in preview_jobs)]
   return self.respond({'/api/drafts':visible,'/api/status':dict(app_name='TradeAI',connected=True,last_check='2026-12-27 10:25:00',without_draft=0,work={}),'/api/deals':[],'/api/other':[],'/api/handled':[],'/api/me':{'email':'alex@example.com','can_view_usage':True},'/api/prices':sample_prices}.get(p,{}))
  static=ROOT/'backend/app/static'
  if p in ['/','/inbox']: path=static/'inbox.html'
  elif p=='/usage': path=static/'usage.html'
  elif p.startswith('/inbox/fonts/') and '/' not in p.removeprefix('/inbox/fonts/') and p.endswith('.woff2'): path=static/'fonts'/p.removeprefix('/inbox/fonts/')
  else: self.send_error(404); return
  if not path.is_file(): self.send_error(404); return
  self.send_response(200); self.send_header('Content-Type','text/html' if path.suffix=='.html' else 'font/woff2'); self.end_headers(); self.wfile.write(path.read_bytes())
 def respond(self,data):
  self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(data).encode())
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or '{}')
  if self.path=='/api/mailbox/refresh':return self.respond(sample_mailbox)
  if self.path.startswith('/api/drafts/') and self.path.endswith('/queue-send'):
   existing=next((j for j in preview_jobs if j['request_key']==body['request_key']),None)
   if existing:return self.respond(dict(existing,server_now=datetime.now(timezone.utc).isoformat()))
   moment=datetime.now(timezone.utc)
   job=dict(id=str(uuid4()),draft_id=int(self.path.split('/')[3]),request_key=body['request_key'],text=body['text'],from_address='sales@example.test',to_address='customer@example.test',subject='Synthetic preview only',status='queued',problem=None,provider_message_id=None,due_at=(moment+timedelta(seconds=10)).isoformat(),created_at=moment.isoformat())
   preview_jobs.append(job);return self.respond(dict(job,server_now=moment.isoformat()))
  if self.path.startswith('/api/outbox/') and self.path.endswith('/undo'):
   job=next((j for j in preview_jobs if j['id']==self.path.split('/')[3]),None)
   if job and job['status']=='queued':job['status']='cancelled';return self.respond(dict(job,server_now=datetime.now(timezone.utc).isoformat()))
   self.send_error(409,'This synthetic queue entry is no longer pending');return
  if self.path=='/api/prices/match':
   result=[]
   for name in body.get('texts',[]):
    found=[product for product in sample_prices if ('sunflower' in name.lower() and 'sunflower' in product['name'].lower()) or ('olive' in name.lower() and 'olive' in product['name'].lower())]
    result.append(dict(sure=len(found)==1,products=found))
   return self.respond(result)
  if self.path.endswith('/chat'): return self.respond(dict(answer='Synthetic preview: live AI editing is disabled here. Use the signed-in app for assistant edits.',warnings=[],reply=None))
  self.send_error(403,'Synthetic preview: actions are not submitted')
if __name__ == '__main__':
 import argparse
 parser=argparse.ArgumentParser(description='Synthetic Review Desk preview; no application/database/mail/model imports.')
 parser.add_argument('--port',type=int,default=8765)
 args=parser.parse_args()
 print(f'Synthetic preview of {ROOT}: http://127.0.0.1:{args.port}/',flush=True)
 ThreadingHTTPServer(('127.0.0.1',args.port),Handler).serve_forever()
