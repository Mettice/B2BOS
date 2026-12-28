"""Provider folder tests with synthetic data; no network or AI calls."""
import asyncio
from datetime import datetime

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Email, MailboxSnapshot
from app.services import mailbox_folders as folders, conversation_service
from app.repositories import draft_repository
from app.api import inbox


@pytest.fixture
def db(monkeypatch):
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine)
    for module in [folders,conversation_service,draft_repository]:monkeypatch.setattr(module,'SessionLocal',factory)
    yield factory
    engine.dispose()


def message(number):
    return {'messageId':str(number),'folderId':'i','threadId':'t','fromAddress':'sender@example.test','toAddress':'recipient@example.test','subject':'Synthetic subject','receivedTime':'1709887053409','summary':'Synthetic preview'}


@pytest.mark.parametrize('metadata,expected',[
    ({'status':'0'},'unread'),({'status':0},'unread'),
    ({'status':'1'},'read'),({'status':1},'read'),
    ({'isRead':False},'unread'),({'unread':False},'read'),
    ({'status':'read'},'read'),({'status':'unread'},'unread'),
    ({},'unknown'),({'status':'unexpected'},'unknown'),
    ({'status2':'1'},'unknown'),({'status':None},'unknown'),
])
def test_read_status_uses_known_values_only(metadata,expected):
    assert folders.message_read_state(metadata)==expected


def test_refresh_types_moves_and_drafts_remain_separate(db,monkeypatch):
    calls=[]
    async def get(account,path,params=None):
        calls.append((path,params))
        if path=='folders':return [{'folderId':kind[0],'folderType':kind,'folderName':kind,'path':'/'+kind}for kind in ['Inbox','Sent','Drafts']]+[{'folderId':'custom','folderType':'Inbox','folderName':'Customer archive','path':'/Customers'}]
        return [message({'I':'1','S':'2','D':'3'}[params['folderId']])]
    monkeypatch.setattr(folders,'_get',get)
    with db() as session:
        session.add(Email(account_id='a',message_id='2',folder_id='old',thread_id='t',sender='sender@example.test',subject='s',body='original'))
        session.commit()
    result=asyncio.run(folders.refresh_mailbox_folders('a'))
    assert result=={'folders':4,'messages':3}
    snapshot=folders.get_mailbox_snapshots()[0]
    assert [f['type']for f in snapshot['folders']]==['inbox','sent','drafts','custom']
    assert snapshot['folders'][2]['messages'][0]['message_id']=='3'
    assert not snapshot['folders'][3]['available']
    with db() as session:
        email=session.query(Email).one()
        assert email.folder_id=='S' and email.body=='original'
        assert session.query(Email).count()==1  # provider drafts never become AI input
    assert len(calls)==4


def test_failed_refresh_retains_last_snapshot(db,monkeypatch):
    with db() as session:
        session.add(MailboxSnapshot(account_id='a',folders=[{'id':'i','type':'inbox','messages':[{'message_id':'1'}]}]))
        session.commit()
    async def fail(*args,**kwargs):raise HTTPException(403,'Reconnect Zoho to grant folder-read access.')
    monkeypatch.setattr(folders,'_get',fail)
    assert 'problem' in asyncio.run(folders.refresh_mailbox_folders('a'))
    snapshot=folders.get_mailbox_snapshots()[0]
    assert snapshot['folders'][0]['messages'][0]['message_id']=='1'
    assert 'Reconnect' in snapshot['problem']


def test_bounded_pages_and_repeated_pages(db,monkeypatch):
    pages=[]
    async def get(account,path,params=None):
        if path=='folders':return [{'folderId':'s','folderType':'Sent','folderName':'Sent','path':'/Sent'}]
        pages.append(params['start'])
        return [message(i)for i in range(params['start'],params['start']+100)]
    monkeypatch.setattr(folders,'_get',get)
    asyncio.run(folders.refresh_mailbox_folders('a'))
    item=folders.get_mailbox_snapshots()[0]['folders'][0]
    assert len(item['messages'])==500 and not item['complete']
    assert pages==[1,101,201,301,401]
    async def repeated(account,path,params=None):
        if path=='folders':return [{'folderId':'s','folderType':'Sent','folderName':'Sent','path':'/Sent'}]
        return [message(i)for i in range(100)]
    monkeypatch.setattr(folders,'_get',repeated)
    asyncio.run(folders.refresh_mailbox_folders('a'))
    assert len(folders.get_mailbox_snapshots()[0]['folders'][0]['messages'])==100


def test_conversation_excludes_unsent_drafts_and_other_excludes_sent(db,monkeypatch):
    with db() as session:
        session.add(MailboxSnapshot(account_id='a',folders=[{'id':k,'type':v,'messages':[]}for k,v in [('i','inbox'),('s','sent'),('d','drafts')]]))
        for number,folder in enumerate(['i','s','d'],1):
            session.add(Email(account_id='a',message_id=str(number),folder_id=folder,thread_id='t'+str(number),sender='sales@example.test',recipient='customer@example.test',subject='s',body='body',message_text='body',received_at=datetime(2026,1,number)))
        session.commit()
    monkeypatch.setattr(conversation_service,'get_thread_attachments',lambda *_:{})
    assert conversation_service.load_conversation('a','t3')==[]
    assert len(conversation_service.load_conversation('a','t2'))==1
    assert [row['thread_id']for row in draft_repository.list_other_threads()]==['t1']


def test_folder_reader_uses_verified_message_and_read_only_content(db,monkeypatch):
    with db() as session:
        session.add(MailboxSnapshot(account_id='a',folders=[{'id':'d','type':'drafts','messages':[{'message_id':'1','subject':'Draft'}]}]))
        session.commit()
    calls=[]
    async def content(*args):calls.append(args);return '<p>Draft content</p>'
    monkeypatch.setattr(inbox,'fetch_email_content',content)
    app=FastAPI();app.include_router(inbox.router)
    client=TestClient(app)
    assert client.get('/api/mailbox').json()[0]['folders'][0]['type']=='drafts'
    result=client.get('/api/mailbox/a/d/1')
    assert result.status_code==200 and 'Draft content' in result.json()['body']
    assert client.get('/api/mailbox/a/d/missing').status_code==404
    assert calls==[('a','1','d')]


def test_known_messages_refresh_read_state_without_importing_or_ai(db,monkeypatch):
    status=['0'];calls=[]
    async def get(account,path,params=None):
        calls.append(path)
        if path=='folders':return [{'folderId':'i','folderType':'Inbox','folderName':'Inbox','path':'/Inbox'}]
        return [{**message(1),'status':status[0]}]
    monkeypatch.setattr(folders,'_get',get)
    asyncio.run(folders.refresh_mailbox_folders('a'))
    assert folders.get_mailbox_snapshots()[0]['folders'][0]['messages'][0]['read_state']=='unread'
    status[0]='1'
    asyncio.run(folders.refresh_mailbox_folders('a'))
    assert folders.get_mailbox_snapshots()[0]['folders'][0]['messages'][0]['read_state']=='read'
    with db() as session:assert session.query(Email).count()==0
    assert calls==['folders','messages/view','folders','messages/view']


def test_read_status_endpoint_only_refreshes_folder_metadata(db,monkeypatch):
    calls=[]
    async def refresh(account):calls.append(account);return {'folders':3}
    monkeypatch.setattr(inbox,'connected_accounts',lambda:['synthetic-account'])
    monkeypatch.setattr(inbox,'refresh_mailbox_folders',refresh)
    app=FastAPI();app.include_router(inbox.router);client=TestClient(app)
    assert client.post('/api/mailbox/refresh',json={'refresh':False}).status_code==400
    assert calls==[]
    assert client.post('/api/mailbox/refresh',json={'refresh':True}).status_code==200
    assert calls==['synthetic-account']
