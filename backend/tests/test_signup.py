"""Public onboarding tests use a private SQLite directory and a simulated provider."""
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import auth, signup
from app.core.config import settings
from app.core.passwords import hash_password
from app.core.security import decrypt_token
from app.core.workspace import use_workspace
from app.db import database
from app.db.models import MailboxOwner, Membership, SignupTicket, UserRecord, WorkspaceRecord, ZohoToken
from app.integrations.zoho import zoho_mail
from app.integrations.zoho.zoho_mail import exchange_zoho_code
from app.repositories import signup_repository as registration, user_repository as users, workspace_repository as directory


EMAIL = "client@example.test"
PASSWORD = "a local test password"
ADMIN = "admin@example.test"
CALLBACK = "/auth/zoho/callback"


def primary(email=EMAIL):
    return dict(accountId="7201", type="ZOHO_ACCOUNT", primaryEmailAddress=email,
                emailAddress=[dict(isPrimary=True,isConfirmed=True,mailId=email)])


def headers(client):
    return {"X-Signup-Token":client.get("/api/signup").json()["csrf"]}


def begin(client,email=EMAIL,name="Evergreen Coffee"):
    result = client.post("/api/signup/start",headers=headers(client),json=dict(company=name,email=email))
    assert result.status_code==200, result.text
    params = parse_qs(urlparse(result.json()["url"]).query)
    assert params["code_challenge_method"]==["S256"] and params["access_type"]==["offline"]
    return params["state"][0]


def verify(client,state):
    result = client.get(CALLBACK,params=dict(state=state,code="synthetic-code"))
    assert result.status_code==303 and result.headers["location"]=="/signup"
    return client.get("/api/signup").json()


def complete(client,password=PASSWORD,consent=True):
    return client.post("/api/signup/complete",headers=headers(client),json=dict(password=password,consent=consent))


@pytest.fixture
def world(tmp_path,monkeypatch):
    from app.main import app
    root=create_engine("sqlite:///"+(tmp_path/"directory.db").as_posix())
    database.Base.metadata.create_all(root)
    monkeypatch.setattr(database,"engine",root)
    monkeypatch.setattr(users,"SessionLocal",sessionmaker(bind=root))
    monkeypatch.setenv("WORKSPACE_ADMIN_EMAIL",ADMIN)
    monkeypatch.setenv("PUBLIC_SIGNUP_ENABLED","true")
    monkeypatch.delenv("PUBLIC_SIGNUP_MAX_WORKSPACES",raising=False)
    monkeypatch.setattr(settings,"ZOHO_CLIENT_ID","synthetic")
    monkeypatch.setattr(settings,"ZOHO_CLIENT_SECRET","synthetic")
    monkeypatch.setattr(settings,"ZOHO_API_BASE_URL","https://mail.example.test")
    monkeypatch.setattr(settings,"ZOHO_ACCOUNTS_URL","https://accounts.example.test")
    monkeypatch.setattr(settings,"ZOHO_REDIRECT_URI","https://desk.example.test"+CALLBACK)
    monkeypatch.setattr(signup,"_starts",{})
    monkeypatch.setattr(auth,"_failures",{})
    users.save_user(ADMIN,hash_password(PASSWORD))
    directory.initialize()
    expires=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(hours=1)
    provider=AsyncMock(return_value=([primary()],"fake-access","fake-refresh",expires))
    monkeypatch.setattr(zoho_mail,"exchange_zoho_code",provider)
    start=Mock()
    monkeypatch.setattr(app.state,"start_workspace",start,raising=False)
    client=TestClient(app,follow_redirects=False)
    yield SimpleNamespace(client=client,provider=provider,start=start,app=app,expires=expires)
    with users.SessionLocal() as db:
        for row in db.query(WorkspaceRecord):
            database.company_engine(root,row.id).dispose()
    root.dispose()


def unchanged(world):
    world.start.assert_not_called()
    with users.SessionLocal() as db:
        assert db.query(WorkspaceRecord).count()==1
        assert db.query(UserRecord).count()==1
        assert db.query(Membership).count()==1
        assert db.query(ZohoToken).count()==0


def test_private_signup_roundtrip_and_restart(world):
    client=world.client
    assert client.get("/signup").is_success
    assert client.get("/api/workspaces").status_code==401
    result=verify(client,begin(client,EMAIL.upper()))
    assert result["verified"]==dict(email=EMAIL,company="Evergreen Coffee",existing=False)
    world.provider.assert_awaited_once()
    assert world.provider.await_args.kwargs["verifier"]
    assert "fake-access" not in str(result) and "fake-refresh" not in str(result)
    unchanged(world)
    with users.SessionLocal() as db:
        proof=db.query(SignupTicket).one()
        assert proof.access_token!="fake-access" and proof.refresh_token!="fake-refresh"
    assert complete(client,consent=False).status_code==400
    assert complete(client,"short").status_code==400
    prior=client.cookies.get("desk_session")
    assert complete(client).is_success
    world.start.assert_called_once()
    info=client.get("/api/workspaces").json()
    assert len(info["members"])==len(info["companies"])==info["connected"]==1
    assert info["members"][0]["email"]==EMAIL and info["members"][0]["role"]=="owner"
    assert not info["can_create"] and not info["administrator"] and info["active"]!="primary"
    assert client.get("/api/drafts").json()==client.get("/api/prices").json()==[]
    assert client.post("/api/workspaces/primary/switch",headers={
        "X-Workspace-Scope":client.get("/api/me").json()["scope"]}).status_code==403
    replay=TestClient(world.app)
    replay.cookies.set("desk_session",prior)
    assert complete(replay).status_code==409
    assert len(directory.initialize())==2
    with users.SessionLocal() as db:
        assert db.query(SignupTicket).count()==db.query(ZohoToken).count()==0
        assert db.get(MailboxOwner,"7201").workspace_id==info["active"]
        assert db.query(UserRecord).filter_by(email=EMAIL).one().password_hash!=PASSWORD
    with use_workspace(world.start.call_args.args[0]), database.SessionLocal() as db:
        assert decrypt_token(db.query(ZohoToken).one().refresh_token)=="fake-refresh"
    assert len(directory.memberships(users.get_user_by_email(ADMIN).id))==1
    assert client.post("/api/logout").is_success
    assert client.post("/api/login",json=dict(email=EMAIL,password=PASSWORD)).is_success
    assert client.get("/api/workspaces").json()["active"]==info["active"]


def test_provider_exchange_uses_matching_verifier_and_fixed_region(world,monkeypatch):
    client=world.client
    result=client.post("/api/signup/start",headers=headers(client),json=dict(company="Maple",email=EMAIL))
    params=parse_qs(urlparse(result.json()["url"]).query)
    calls=[]

    def provider(request):
        calls.append(str(request.url))
        if request.method=="POST":
            form=parse_qs(request.content.decode())
            verifier=form["code_verifier"][0]
            challenge=urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
            assert params["code_challenge"]==[challenge]
            assert form["redirect_uri"]==params["redirect_uri"]==[settings.ZOHO_REDIRECT_URI]
            assert form["code"]==["synthetic-code"]
            return httpx.Response(200,json=dict(access_token="fake-access",refresh_token="fake-refresh",
                                                expires_in=3600))
        assert request.headers["authorization"]=="Zoho-oauthtoken fake-access"
        return httpx.Response(200,json=dict(data=[primary()]))

    factory=httpx.AsyncClient
    monkeypatch.setattr(zoho_mail,"exchange_zoho_code",exchange_zoho_code)
    monkeypatch.setattr(zoho_mail.httpx,"AsyncClient",lambda:factory(transport=httpx.MockTransport(provider)))
    client.get(CALLBACK,params={"state":params["state"][0],"code":"synthetic-code",
                                "accounts-server":"https://unrelated.example.test"})
    assert calls==["https://accounts.example.test/oauth/v2/token","https://mail.example.test/api/accounts"]
    assert client.get("/api/signup").json()["verified"]["email"]==EMAIL
    unchanged(world)


def test_oauth_bound_to_browser_state_and_time(world,monkeypatch):
    client=world.client
    assert client.post("/api/signup/start",json=dict(company="Someone",email=EMAIL)).status_code==403
    state=begin(client)
    other=TestClient(world.app,follow_redirects=False)
    assert other.get(CALLBACK,params=dict(state=state,code="test")).status_code==401
    assert verify(client,"wrong")["error"]
    assert client.get(CALLBACK,params=dict(state=state,code="test")).status_code==401
    state=begin(client)
    client.get(CALLBACK,params=dict(state=state,error="access_denied"))
    retry=client.get("/api/signup").json()
    assert "cancelled" in retry["error"]
    assert retry["retry"]==dict(company="Evergreen Coffee", email=EMAIL)
    monkeypatch.setattr(signup,"FLOW_SECONDS",-1)
    state=begin(client)
    assert verify(client,state)["error"]
    world.provider.assert_not_awaited()
    unchanged(world)


@pytest.mark.parametrize("reason",["alias","unconfirmed","different","external","no_refresh","invalid_id"])
def test_unverified_mailbox_never_provisions(world,reason):
    account=primary()
    if reason=="alias": account["emailAddress"][0]["isPrimary"]=False
    if reason=="unconfirmed": account["emailAddress"][0]["isConfirmed"]=False
    if reason=="different": account=primary("unexpected@example.test")
    if reason=="external": account["type"]="OTHER"
    if reason=="invalid_id": account["accountId"]=""
    world.provider.return_value=([account],"a",None if reason=="no_refresh" else "r",world.expires)
    assert verify(world.client,begin(world.client))["error"]
    assert complete(world.client).status_code==409
    unchanged(world)


def test_one_mailbox_cannot_join_two_companies(world):
    a=world.client
    b=TestClient(world.app,follow_redirects=False)
    assert verify(a,begin(a))["verified"]
    assert verify(b,begin(b))["verified"]
    assert complete(a).is_success
    assert complete(b).status_code==409
    assert "already connected" in verify(b,begin(b))["error"]
    assert len(directory.initialize())==2
    world.start.assert_called_once()


def test_expiration_and_cancellation(world):
    client=world.client
    verify(client,begin(client))
    assert client.post("/api/signup/cancel",headers=headers(client)).is_success
    assert complete(client).status_code==409
    verify(client,begin(client))
    with users.SessionLocal() as db:
        db.query(SignupTicket).update(dict(expires_at=datetime(2001,1,1)))
        db.commit()
    assert complete(client).status_code==409
    registration.purge_expired()
    with users.SessionLocal() as db:
        assert not db.query(SignupTicket).count()
    unchanged(world)


def test_existing_identity_requires_password_and_keeps_memberships(world):
    users.save_user(EMAIL,hash_password(PASSWORD))
    before=users.get_user_by_email(EMAIL)
    client=world.client
    assert verify(client,begin(client))["verified"]["existing"]
    assert complete(client,"an incorrect password").status_code==401
    assert len(directory.memberships(before.id))==1
    assert complete(client).is_success
    assert users.get_user_by_email(EMAIL).password_hash==before.password_hash
    assert len(directory.memberships(before.id))==2
    assert client.get("/api/me").json()["workspace"]=="Evergreen Coffee"


def test_registration_switch_rate_limit_and_capacity(world,monkeypatch):
    client=world.client
    monkeypatch.delenv("PUBLIC_SIGNUP_ENABLED")
    assert client.get("/api/signup").json()=={"enabled":False}
    assert 'id="get-started" hidden' in client.get("/login").text
    monkeypatch.setenv("PUBLIC_SIGNUP_ENABLED","false")
    assert client.get("/api/signup").json()=={"enabled":False}
    monkeypatch.setenv("PUBLIC_SIGNUP_ENABLED","true")
    monkeypatch.setenv("PUBLIC_SIGNUP_MAX_WORKSPACES","0")
    assert verify(client,begin(client))["error"]
    for _ in range(11):
        begin(client)
    assert client.post("/api/signup/start",headers=headers(client),json=dict(company="Example",email=EMAIL)).status_code==429
    unchanged(world)


def test_new_owner_cannot_create_operator_via_invitation(world,monkeypatch):
    client=world.client
    verify(client,begin(client))
    assert complete(client).is_success
    email="reserved@example.test"
    monkeypatch.setenv("WORKSPACE_ADMIN_EMAIL",email)
    scope=client.get("/api/me").json()["scope"]
    invite=client.post("/api/workspaces/invitations",headers={"X-Workspace-Scope":scope},
                       json=dict(email=email)).json()
    visitor=TestClient(world.app)
    result=visitor.post("/api/login",json=dict(email=email,password=PASSWORD,invitation=invite["code"]))
    assert result.status_code==400
    assert users.get_user_by_email(email) is None


def test_failure_rolls_back_company_and_grant(world,monkeypatch):
    client=world.client
    verify(client,begin(client))
    with monkeypatch.context() as patch:
        patch.setattr(registration,"prepare_company",Mock(side_effect=RuntimeError("test rollback")))
        with pytest.raises(RuntimeError,match="test rollback"):
            complete(client)
    unchanged(world)
    with users.SessionLocal() as db:
        assert not db.get(MailboxOwner,"7201") and db.query(SignupTicket).count()==1
    assert complete(client).is_success
