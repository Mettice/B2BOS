import json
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
items[0]['conversation'][-1]['attachments']=[dict(id=900,name='sample-specification.pdf',size=len(sample_pdf),from_scan=False,problem=None)]

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def do_GET(self):
  p=self.path.split('?')[0]
  if p=='/api/attachments/900/file':
   self.send_response(200); self.send_header('Content-Type','application/pdf'); self.send_header('Content-Disposition','attachment; filename=sample-specification.pdf'); self.end_headers(); self.wfile.write(sample_pdf); return
  if p=='/api/attachments/900/text': return self.respond({'text':'Synthetic product specification. This is an invented preview file.'})
  if p.startswith('/api/'):

   return self.respond({'/api/drafts':items,'/api/status':dict(app_name='TradeAI',connected=True,last_check='2026-12-27 10:25:00',without_draft=0,work={}),'/api/deals':[],'/api/other':[],'/api/handled':[],'/api/me':{'email':'alex@example.com'},'/api/prices':sample_prices}.get(p,{}))
  static=ROOT/'backend/app/static'
  if p in ['/','/inbox']: path=static/'inbox.html'
  elif p.startswith('/inbox/fonts/') and '/' not in p.removeprefix('/inbox/fonts/') and p.endswith('.woff2'): path=static/'fonts'/p.removeprefix('/inbox/fonts/')
  else: self.send_error(404); return
  if not path.is_file(): self.send_error(404); return
  self.send_response(200); self.send_header('Content-Type','text/html' if path.suffix=='.html' else 'font/woff2'); self.end_headers(); self.wfile.write(path.read_bytes())
 def respond(self,data):
  self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(data).encode())
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or '{}')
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
