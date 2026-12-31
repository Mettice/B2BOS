"""Synthetic multi-company test. All storage is disposable and providers are stubbed."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.passwords import hash_password
from app.core.workspace import PRIMARY, current, runtime, use_workspace
from app.db import database
from app.db.models import (
    AttachmentRecord, CatalogRecord, Email, Invitation, MailboxSnapshot,
    OutboxJob, PriceRecord, ReplyDraftRecord, UserRecord, ZohoToken,
)
from app.repositories import user_repository as users, workspace_repository as directory
from app.services import catalog_service, outbox_service, sync_scheduler, usage_service
from app.services.message_direction import get_company_addresses

ADMIN, MEMBER, PW = "boss@example.test", "casey@example.test", "an invented password"
STAMP = datetime.now(timezone.utc).replace(tzinfo=None)


def sign_in(client, email=ADMIN, invitation=None, password=PW):
    return client.post("/api/login", json=dict(email=email, password=password, invitation=invitation))


def scope(client):
    return {"X-Workspace-Scope":client.get("/api/me").json()["scope"]}


def switch(client, key):
    return client.post(f"/api/workspaces/{key}/switch", headers=scope(client))


def invite(client, email=MEMBER, role="member"):
    r = client.post("/api/workspaces/invitations", headers=scope(client), json=dict(email=email, role=role))
    assert r.is_success, r.text
    return r.json()["code"]


@pytest.fixture
def world(tmp_path, monkeypatch):
    from app.main import app

    root = create_engine("sqlite:///" + (tmp_path/"local.db").as_posix())
    database.Base.metadata.create_all(root)
    monkeypatch.setattr(database,"engine",root)
    monkeypatch.setattr(usage_service,"engine",root)
    monkeypatch.setattr(users,"SessionLocal",sessionmaker(bind=root))
    monkeypatch.setenv("WORKSPACE_ADMIN_EMAIL",ADMIN)
    monkeypatch.setenv("USAGE_ADMIN_EMAIL",ADMIN)
    monkeypatch.setenv("COMPANY_EMAIL_ADDRESSES","sales@one.example.test")
    monkeypatch.setattr(settings, "COMPANY_NAME", "Company One")
    monkeypatch.setattr(settings, "EMAIL_SYNC_INTERVAL_MINUTES", 0)
    # This account and its data predate the workspace directory.
    with users.SessionLocal() as db:
        db.add(UserRecord(email=ADMIN, password_hash=hash_password(PW), session_version=1))
        db.add(PriceRecord(name="One", case_text="12", category="drink", unit_price=1, updated_at=STAMP))
        db.commit()
    directory.initialize()
    a, b = [TestClient(app, follow_redirects=False) for _ in range(2)]
    assert sign_in(a).is_success
    assert sign_in(b).is_success
    created = a.post("/api/workspaces", headers=scope(a), json={
        "name":"Company Two", "addresses":["orders@two.example.test"]})
    assert created.is_success, created.text
    target = created.json()["id"]
    assert switch(b,target).is_success
    spaces = {s.id:s for s in directory.initialize()}
    yield SimpleNamespace(one=a, two=b, space=spaces[target], key=target, app=app,
                          guest=TestClient(app,follow_redirects=False))
    for key in spaces:
        database.company_engine(root,key).dispose()


def fill(label, account, address):
    with database.SessionLocal() as db:
        db.add(Email(account_id=account, message_id="m", folder_id="in", thread_id="one",
                     body=label, message_text=label, sender="buyer@example.test",
                     subject=label, recipient=address, received_at=STAMP))
        db.flush()
        db.add(AttachmentRecord(email_id=1, zoho_id="one", name=label+".txt", size=5, text=label,
                                from_scan=False, problem="", created_at=STAMP))
        db.add(CatalogRecord(name=label+".pdf", content=label.encode(), pages=1, unread_pages=[],
                             empty_pages=[], left_out=0, uploaded_at=STAMP))
        db.add(MailboxSnapshot(account_id=account, folders=[
            dict(id="in", type="inbox", messages=[dict(message_id="m", subject=label)])]))
        db.add(ZohoToken(account_id=account, access_token="synthetic", refresh_token="synthetic",
                         expires_at=STAMP+timedelta(days=1)))
        db.add(ReplyDraftRecord(account_id=account, thread_id="one", answers_message_id="m",
            contact_type="buyer", urgency="normal", urgency_reason="", customer_wants=label,
            missing_information=[], points_to_check=[], draft=label, warnings=[], model_used="demo"))
        db.commit()


def test_old_data_and_overlapping_record_ids(world):
    a,b = world.one, world.two
    assert a.get("/api/prices").json()[0]["name"] == "One"
    assert b.get("/api/prices").json() == []
    fill("Alpha","aa","sales@one.example.test")
    with use_workspace(world.space), database.SessionLocal() as db:
        db.add(PriceRecord(name="Two",case_text="12",category="drink",unit_price=2,updated_at=STAMP))
        db.commit()
        fill("Beta","bb","orders@two.example.test")
    assert a.get("/api/threads/bb/one").status_code == 404
    assert b.get("/api/threads/aa/one").status_code == 404
    assert b.get("/api/mailbox/aa/in/m").status_code == 404
    for client,label,other in [(a,"Alpha","Beta"),(b,"Beta","Alpha")]:
        for endpoint in ("drafts","attachments/1/text","catalog/file","mailbox","drafts/1/send-preview"):
            response = client.get("/api/"+endpoint)
            assert response.status_code == 200 and label in response.text and other not in response.text
    assert b.patch("/api/prices/1",headers=scope(b),json={"unit_price":9}).is_success
    assert a.get("/api/prices").json()[0]["unit_price"] == 1
    assert b.get("/api/prices").json()[0]["unit_price"] == 9
    assert a.get("/api/usage").json()["days"][-1]["imports"] == 1
    assert b.get("/api/usage").json()["neon"] == {"state":"private"}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda c:c.get("/api/catalog/file").text,[a,b]*10))
    assert results == ["Alpha","Beta"]*10


def test_stale_tab_can_neither_read_nor_write_other_company(world):
    client=world.one
    old=scope(client)
    assert switch(client, world.key).is_success
    assert client.get("/api/prices",headers=old).status_code==409
    assert client.get("/api/catalog/file",params={"scope":old["X-Workspace-Scope"]}).status_code==409
    assert client.post("/sync/run",headers=old).status_code==409
    assert client.post("/sync/run").status_code==409
    assert switch(client,uuid4().hex).status_code==403
    assert client.get("/api/me").json()["workspace"]=="Company Two"


def test_invites_password_and_revocation(world):
    owner,guest=world.two,world.guest
    code=invite(owner)
    assert sign_in(guest,"wrong@example.test",code).status_code==400
    assert sign_in(guest,MEMBER,code).is_success
    assert sign_in(TestClient(world.app),MEMBER,code).status_code==400
    assert len(guest.get("/api/workspaces").json()["companies"])==1
    assert switch(guest,PRIMARY).status_code==403
    assert guest.get("/usage").status_code==403
    assert guest.get("/auth/zoho").status_code==403
    assert guest.post("/api/workspaces",json={"name":"New","addresses":[MEMBER]},headers=scope(guest)).status_code==403
    assert guest.post("/api/workspaces/invitations",json={"email":ADMIN},headers=scope(guest)).status_code==403
    assert guest.put("/sync/settings?interval_minutes=0",headers=scope(guest)).status_code==403
    uid=users.get_user_by_email(MEMBER).id
    assert world.one.delete(f"/api/workspaces/members/{uid}",headers=scope(world.one)).status_code==404
    assert owner.delete(f"/api/workspaces/members/{uid}",headers=scope(owner)).status_code==200
    assert guest.get("/api/mailbox").status_code==401
    assert sign_in(guest,MEMBER).status_code==403
    directory.initialize()
    assert directory.memberships(uid)==[]
    another=invite(owner)
    assert sign_in(guest,MEMBER,another,"incorrect password").status_code==401
    assert sign_in(guest,MEMBER,another).is_success


def test_reissue_expiry_and_revocation(world):
    owner,guest=world.two,world.guest
    first=invite(owner)
    second=invite(owner)
    assert sign_in(guest,MEMBER,first).status_code==400
    entry=owner.get("/api/workspaces").json()["invites"][0]
    assert owner.delete("/api/workspaces/invitations/"+entry["id"],headers=scope(owner)).is_success
    assert sign_in(guest,MEMBER,second).status_code==400
    last=invite(owner)
    with users.SessionLocal() as db:
        db.query(Invitation).update({"expires_at":STAMP-timedelta(hours=1)})
        db.commit()
    assert sign_in(guest,MEMBER,last).status_code==400
    assert users.get_user_by_email(MEMBER) is None


def test_client_handoff_removes_provisioner_access(world):
    owner,guest=world.two,world.guest
    path="/api/workspaces/handoff"
    assert owner.post(path,headers=scope(owner)).status_code==409
    assert sign_in(guest,MEMBER,invite(owner,role="owner")).is_success
    other_tab=TestClient(world.app)
    assert sign_in(other_tab).is_success and switch(other_tab,world.key).is_success
    assert guest.post(path,headers=scope(guest)).status_code==403
    assert owner.post(path,headers=scope(owner)).is_success
    assert other_tab.get("/api/drafts").status_code==401
    assert switch(owner,world.key).status_code==403
    assert len(guest.get("/api/workspaces").json()["members"])==1
    assert guest.get("/api/usage").is_success


def test_runtime_scopes_and_background_metering(world):
    before=database.review_revision()
    async def work():
        with use_workspace(world.space):
            runtime().catalog_problem="beta only"
            runtime().paused=True
            assert get_company_addresses()=={"orders@two.example.test"}
            await usage_service.record_ai_usage("chat",SimpleNamespace(
                model="claude-sonnet-5-6",usage=SimpleNamespace(input_tokens=12,output_tokens=4)))
            assert await asyncio.to_thread(lambda:current().id)==world.key
            assert sync_scheduler.sync_progress()["paused_for_usage"]
        assert get_company_addresses()=={"sales@one.example.test"}
        assert catalog_service.get_reading()["problem"]!="beta only"
    asyncio.run(work())
    assert database.review_revision()==before
    assert not world.one.get("/api/usage").json()["ai"]
    assert world.two.get("/api/usage").json()["ai"][0]["tokens"]==16


def test_oauth_state_and_mailbox_claims_do_not_cross_workspaces(world,monkeypatch):
    import app.main as main
    monkeypatch.setattr(main,"generate_oauth_url",lambda:("https://example.test","synthetic-state"))
    assert world.one.get("/auth/zoho").status_code==307
    assert switch(world.one,world.key).is_success
    assert world.one.get("/auth/zoho/callback?state=synthetic-state&code=x").status_code==400
    directory.claim_mailbox("account-a")
    with use_workspace(world.space):
        with pytest.raises(HTTPException) as denied:
            directory.claim_mailbox("account-a")
        assert denied.value.status_code==409
        directory.claim_mailbox("account-b")


def test_outbox_isolated_and_revoked_approval_never_sent(world,monkeypatch):
    guest=world.guest
    assert sign_in(guest,MEMBER,invite(world.two)).is_success
    with use_workspace(world.space):
        fill("Beta","bb","orders@two.example.test")
        job=outbox_service.queue_reply(1,"Thank you",str(uuid4()),MEMBER)
        with database.SessionLocal() as db:
            db.get(OutboxJob,job["id"]).due_at=STAMP
            db.commit()
    assert outbox_service.list_jobs(MEMBER)==[]
    uid=users.get_user_by_email(MEMBER).id
    assert world.two.delete(f"/api/workspaces/members/{uid}",headers=scope(world.two)).is_success
    send=AsyncMock()
    monkeypatch.setattr(outbox_service,"deliver",send)
    with use_workspace(world.space):
        asyncio.run(outbox_service.process_due_jobs())
        assert outbox_service.list_jobs(MEMBER)[0]["status"]=="failed"
    send.assert_not_awaited()


def test_workers_receive_their_own_context_even_after_creation(world, monkeypatch):
    import app.main as main
    observed = set()

    async def worker(kind):
        space = current()
        await asyncio.sleep(0)
        assert current() == space
        observed.add((kind,space.id))

    monkeypatch.setattr(main,"run_email_sync_forever",lambda:worker("sync"))
    monkeypatch.setattr(main,"run_outbox_forever",lambda:worker("outbox"))
    monkeypatch.setattr(main,"recover_interrupted_jobs",lambda:observed.add(("recover",current().id)))
    with TestClient(world.app) as client:
        assert sign_in(client).is_success
        new=client.post("/api/workspaces",headers=scope(client),
                        json={"name":"Third","addresses":["three@example.test"]})
        assert new.is_success
        third=new.json()["id"]
    assert observed == {(kind,key) for kind in ("sync","outbox","recover")
                        for key in (PRIMARY,world.key,third)}


def test_zoho_callback_checks_address_and_writes_only_active_workspace(world,monkeypatch):
    import app.main as main
    from app.core.security import decrypt_token

    class Provider:
        email = "sales@one.example.test"
        async def __aenter__(self):
            return self
        async def __aexit__(self,*args):
            pass
        async def post(self,*args,**kwargs):
            return SimpleNamespace(status_code=200,json=lambda:dict(
                access_token="synthetic",refresh_token="refresh",expires_in=3600))
        async def get(self,*args,**kwargs):
            return SimpleNamespace(status_code=200,json=lambda:dict(
                data=[dict(accountId="two",primaryEmailAddress=self.email)]))

    monkeypatch.setattr(main,"generate_oauth_url",lambda:("https://example.test","synthetic-state"))
    from app.integrations.zoho import zoho_mail
    monkeypatch.setattr(zoho_mail.httpx,"AsyncClient",Provider)
    owner=world.two
    callback="/auth/zoho/callback?state=synthetic-state&code=x"
    owner.get("/auth/zoho")
    assert owner.get(callback).status_code==400
    Provider.email="orders@two.example.test"
    owner.get("/auth/zoho")
    assert owner.get(callback,headers={"accept":"text/html"}).status_code==303
    assert owner.get(callback).status_code==400
    assert owner.get("/api/workspaces").json()["connected"]==1
    assert world.one.get("/api/workspaces").json()["connected"]==0
    with use_workspace(world.space),database.SessionLocal() as db:
        token=db.query(ZohoToken).one()
        assert token.access_token!="synthetic" and decrypt_token(token.access_token)=="synthetic"
    assert sync_scheduler.connected_accounts()==[]
