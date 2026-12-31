"""Frozen-time tests: no real mailbox or sending provider is used."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.outbox import router
from app.db.models import Base, Email, OutboxJob, ReplyDraftRecord, ZohoToken
from app.services import outbox_service as outbox
from tests.test_inbox import make_draft
REAL_DELIVER=outbox.deliver


@pytest.fixture
def world(monkeypatch):
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine);factory=sessionmaker(bind=engine)
    monkeypatch.setattr(outbox,'SessionLocal',factory)
    clock=[datetime(2026,12,27,10,0,0)]
    monkeypatch.setattr(outbox,'now',lambda:clock[0])
    monkeypatch.setattr(outbox,'get_company_addresses',lambda:{'sales@example.test'})
    monkeypatch.setattr(outbox,'get_active_member',lambda _:object())
    monkeypatch.setenv('SEND_UNDO_SECONDS','10')
    with factory() as db:
        draft=make_draft(1);draft.account_id='a';draft.thread_id='t';draft.answers_message_id='m'
        db.add(draft)
        db.add(Email(account_id='a',thread_id='t',message_id='m',folder_id='i',sender='customer@example.test',recipient='sales@example.test',subject='Soap enquiry',body='Please quote',message_text='Please quote',received_at=clock[0]))
        db.add(ZohoToken(account_id='a',access_token='synthetic',refresh_token='synthetic',expires_at=clock[0]+timedelta(days=1)))
        db.commit()
    calls=[]
    async def deliver(job):calls.append(job.id);return 'receipt-1'
    monkeypatch.setattr(outbox,'deliver',deliver)
    yield SimpleNamespace(db=factory,clock=clock,calls=calls,key=str(uuid4()))
    engine.dispose()


def queue(w,**kwargs):
    return outbox.queue_reply(1,kwargs.pop('text','Hello, EUR 10 per case, EXW.'),kwargs.pop('key',w.key),'owner@example.test',**kwargs)


def state(w):
    with w.db() as db:return db.get(ReplyDraftRecord,1).status


def test_worker_stops_database_reads_when_idle_and_wakes_on_approval(world, monkeypatch):
    from sqlalchemy import event
    from threading import Event

    queries = []
    event.listen(world.db.kw['bind'], 'before_cursor_execute',
                 lambda *args: queries.append(args[2]))
    monkeypatch.setattr(outbox.runtime(), 'outbox_pending', Event())
    ticks = []

    async def tick(seconds):
        assert seconds == .5
        ticks.append(len(queries))
        if len(ticks) == 4:
            assert ticks[0] and len(set(ticks)) == 1
            queue(world)
        if len(ticks) == 5:
            assert not world.calls
            world.clock[0] += timedelta(seconds=10)
        if len(ticks) == 8:
            assert len(world.calls) == 1
            assert ticks[-1] == ticks[-2]
            raise asyncio.CancelledError

    monkeypatch.setattr(outbox.asyncio, 'sleep', tick)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(outbox.run_outbox_forever())


def test_no_delivery_or_sent_mark_before_deadline_and_undo(world):
    w=world;job=queue(w)
    assert state(w)=='queued'
    asyncio.run(outbox.process_due_jobs());assert not w.calls
    w.clock[0]+=timedelta(seconds=9.9)
    asyncio.run(outbox.process_due_jobs());assert not w.calls
    assert outbox.cancel_job(job['id'],'owner@example.test')['status']=='cancelled'
    w.clock[0]+=timedelta(seconds=20)
    asyncio.run(outbox.process_due_jobs());assert not w.calls
    assert state(w)=='waiting'


def test_success_claims_once_and_only_then_marks_sent(world):
    w=world;job=queue(w)
    assert queue(w)['id']==job['id']  # repeated HTTP approval is idempotent
    with pytest.raises(HTTPException):queue(w,key=str(uuid4()))
    w.clock[0]+=timedelta(seconds=10)
    asyncio.run(outbox.process_due_jobs());asyncio.run(outbox.process_due_jobs())
    assert w.calls==[job['id']]
    assert state(w)=='sent'
    with w.db() as db:
        row=db.get(OutboxJob,job['id']);assert row.provider_message_id=='receipt-1'
        assert db.get(ReplyDraftRecord,1).final_reply==job['text']
    with pytest.raises(HTTPException):outbox.cancel_job(job['id'],'owner@example.test')


def test_ambiguous_delivery_never_retries_and_needs_explicit_resolution(world,monkeypatch):
    w=world;job=queue(w)
    async def timeout(job):w.calls.append(job.id);raise httpx.ReadTimeout('synthetic timeout')
    monkeypatch.setattr(outbox,'deliver',timeout)
    w.clock[0]+=timedelta(seconds=10)
    asyncio.run(outbox.process_due_jobs());asyncio.run(outbox.process_due_jobs())
    assert len(w.calls)==1 and state(w)=='send_unknown'
    with pytest.raises(HTTPException):queue(w,key=str(uuid4()))
    assert outbox.resolve_job(job['id'],'owner@example.test','not_sent')['status']=='cancelled'
    assert state(w)=='waiting'


def test_restart_cancels_pending_without_sending(world):
    w=world;queue(w);outbox.recover_interrupted_jobs()
    w.clock[0]+=timedelta(seconds=20)
    asyncio.run(outbox.process_due_jobs())
    assert not w.calls and state(w)=='waiting'


def test_interrupted_claim_becomes_uncertain_on_restart(world):
    w=world;job=queue(w)
    with w.db() as db:db.get(OutboxJob,job['id']).status='sending';db.commit()
    outbox.recover_interrupted_jobs()
    assert state(w)=='send_unknown' and not w.calls
    outbox.resolve_job(job['id'],'owner@example.test','sent')
    assert state(w)=='sent'


@pytest.mark.parametrize('text,attachments',[('Hello [PRICE: soap]',False),('',False),('Please find the catalog attached.',False),('Hello',True)])
def test_blanks_and_attachments_cannot_be_queued(world,text,attachments):
    with pytest.raises(HTTPException):queue(world,text=text,has_attachments=attachments)
    assert state(world)=='waiting' and not world.calls


def test_new_message_aborts_old_approval_without_delivery(world):
    w=world;queue(w)
    with w.db() as db:
        db.add(Email(account_id='a',thread_id='t',message_id='new',folder_id='i',sender='customer@example.test',recipient='sales@example.test',subject='New information',body='Changed terms',received_at=w.clock[0]+timedelta(seconds=1)))
        db.commit()
    w.clock[0]+=timedelta(seconds=10);asyncio.run(outbox.process_due_jobs())
    assert not w.calls and state(w)=='waiting'


def test_rejection_restores_draft_without_auto_retry(world,monkeypatch):
    w=world;queue(w)
    async def rejected(job):w.calls.append(job.id);raise outbox.DeliveryRejected('Reconnect Zoho')
    monkeypatch.setattr(outbox,'deliver',rejected)
    w.clock[0]+=timedelta(seconds=10);asyncio.run(outbox.process_due_jobs());asyncio.run(outbox.process_due_jobs())
    assert len(w.calls)==1 and state(w)=='waiting'


def test_endpoints_bind_undo_to_the_approving_user(world):
    w=world;identity=['owner@example.test'];app=FastAPI()
    @app.middleware('http')
    async def user(request,call_next):request.state.email=identity[0];return await call_next(request)
    app.include_router(router);client=TestClient(app)
    preview=client.get('/api/drafts/1/send-preview').json()
    assert preview['to_address']=='customer@example.test' and preview['undo_seconds']==10
    result=client.post('/api/drafts/1/queue-send',json={'text':'Hello','request_key':w.key})
    assert result.status_code==200 and not w.calls
    identity[0]='another@example.test'
    assert client.get('/api/outbox').json()==[]
    assert client.post('/api/outbox/'+result.json()['id']+'/undo',json={'confirm':True}).status_code==404
    identity[0]='owner@example.test'
    assert client.post('/api/outbox/'+result.json()['id']+'/undo',json={'confirm':True}).status_code==200


@pytest.mark.parametrize('outcome,expected',[('success','sent'),('rejected','waiting'),('timeout','send_unknown'),('missing_receipt','send_unknown')])
def test_provider_adapter_is_only_called_after_delay(world,monkeypatch,outcome,expected):
    w=world;requests=[]
    async def token(_):return 'synthetic-not-a-token'
    monkeypatch.setattr(outbox,'get_valid_access_token',token)
    monkeypatch.setattr(outbox,'deliver',REAL_DELIVER)
    monkeypatch.setattr(outbox.settings,'ZOHO_API_BASE_URL','https://mail.example.test')
    def handler(request):
        requests.append(request)
        if request.method=='GET':return httpx.Response(200,json={'data':{'primaryEmailAddress':'sales@example.test'}})
        assert request.url.path=='/api/accounts/a/messages/m'
        if outcome=='timeout':raise httpx.ReadTimeout('synthetic timeout',request=request)
        if outcome=='rejected':return httpx.Response(403,json={'status':{'code':403}})
        return httpx.Response(200,json={'status':{'code':200},'data':{'messageId':'confirmed-1'}if outcome=='success'else {}})
    original=httpx.AsyncClient
    transport=httpx.MockTransport(handler)
    monkeypatch.setattr(outbox.httpx,'AsyncClient',lambda **kwargs:original(transport=transport,**kwargs))
    queue(w)
    asyncio.run(outbox.process_due_jobs());assert requests==[]
    w.clock[0]+=timedelta(seconds=9)
    asyncio.run(outbox.process_due_jobs());assert requests==[]
    w.clock[0]+=timedelta(seconds=1)
    asyncio.run(outbox.process_due_jobs());asyncio.run(outbox.process_due_jobs())
    assert [r.method for r in requests]==['GET','POST']
    assert state(w)==expected


def test_newer_draft_is_preserved_when_old_send_is_cancelled(world):
    w=world;job=queue(w)
    with w.db() as db:
        draft=make_draft(2);draft.account_id='a';draft.thread_id='t';db.add(draft);db.commit()
    outbox.cancel_job(job['id'],'owner@example.test')
    with w.db() as db:
        assert db.get(ReplyDraftRecord,1).status=='superseded'
        assert db.get(ReplyDraftRecord,2).status=='waiting'


def test_queued_and_unknown_replies_cannot_be_reopened(world,monkeypatch):
    from app.repositories import draft_repository
    w=world;monkeypatch.setattr(draft_repository,'SessionLocal',w.db)
    queue(w)
    assert not draft_repository.reopen_draft(1)
    with w.db() as db:db.get(ReplyDraftRecord,1).status='send_unknown';db.commit()
    assert not draft_repository.reopen_draft(1)
