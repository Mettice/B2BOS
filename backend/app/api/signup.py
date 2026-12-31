"""Self-service company registration using the existing Zoho OAuth client."""
import asyncio
from collections import deque
import html
import logging
from pathlib import Path
import secrets
from threading import Event, Lock
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field, SecretStr, StrictBool
from starlette.concurrency import run_in_threadpool

from app.api.auth import sign_in_as, verify_login
from app.api.workspaces import address
from app.core.config import settings
from app.core.passwords import MIN_LENGTH
from app.integrations.zoho import zoho_mail
from app.repositories import signup_repository as signup
from app.repositories import workspace_repository as directory


router = APIRouter()
PAGE = Path(__file__).parent.parent / "static" / "signup.html"
FLOW_SECONDS = 10 * 60
_starts = {}
_lock = Lock()
_cleanup_needed = Event()


def check_request(request):
    token = request.session.get("signup_csrf")
    if not token or not secrets.compare_digest(
        token.encode(), request.headers.get("x-signup-token", "").encode()
    ):
        raise HTTPException(403, "Refresh the signup page and try again.")
    if not settings.public_signup_enabled:
        raise HTTPException(403, "New workspace registration is currently closed.")


def throttle(request):
    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _lock:
        for host in list(_starts):
            times = _starts[host]
            while times and times[0] <= now - FLOW_SECONDS:
                times.popleft()
            if not times:
                del _starts[host]
        if len(_starts.get(key, ())) >= 12 or len(_starts) >= 5000:
            raise HTTPException(429, "Too many signup attempts. Please wait ten minutes.")
        _starts.setdefault(key, deque()).append(now)


async def expire_tickets():
    # Check once after a restart. Avoid waking a sleeping database when idle.
    _cleanup_needed.set()
    while True:
        if _cleanup_needed.is_set():
            _cleanup_needed.clear()
            try:
                if await run_in_threadpool(signup.purge_expired):
                    _cleanup_needed.set()
            except Exception:
                _cleanup_needed.set()
                logging.getLogger(__name__).warning("Could not clear expired signup tickets")
        await asyncio.sleep(FLOW_SECONDS)


class Start(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)


class Complete(BaseModel):
    password: SecretStr
    consent: StrictBool


@router.get("/signup")
def page():
    content = PAGE.read_text(encoding="utf-8")
    return HTMLResponse(content.replace("{{APP_NAME}}", html.escape(settings.APP_NAME)))


@router.get("/api/signup")
def status(request: Request):
    session = request.session
    if not settings.public_signup_enabled:
        return {"enabled": False}
    if not session.get("signup_csrf"):
        session["signup_csrf"] = secrets.token_urlsafe(32)
    error = session.pop("signup_error", None)
    proof = signup.describe(session.get("signup_ticket"))
    if not proof and session.pop("signup_ticket", None):
        error = "Your connection expired. Please connect Zoho again."
    return dict(enabled=True, csrf=session["signup_csrf"], verified=proof, error=error,
                retry=session.pop("signup_retry", None),
                interval=settings.EMAIL_SYNC_INTERVAL_MINUTES)


def cancel_flow(session):
    session.pop("signup_flow", None)
    session.pop("signup_retry", None)
    session.pop("signup_error", None)
    signup.discard(session.pop("signup_ticket", None))


@router.post("/api/signup/cancel")
def cancel(request: Request):
    check_request(request)
    cancel_flow(request.session)
    return {"cancelled": True}


@router.post("/api/signup/start")
def start(body: Start, request: Request):
    check_request(request)
    throttle(request)
    email = address(body.email)
    name = " ".join(body.company.split())
    if not name:
        raise HTTPException(400, "Enter your company name.")
    cancel_flow(request.session)
    request.session.pop("oauth_state", None)
    request.session.pop("oauth_workspace", None)
    verifier = secrets.token_urlsafe(48)
    url, state = zoho_mail.generate_oauth_url(verifier=verifier)
    request.session["signup_flow"] = dict(
        state=state, verifier=verifier, email=email, company=name,
        expires=time.time()+FLOW_SECONDS,
    )
    return {"url": url}


def confirmed_account(accounts, email):
    for account in accounts:
        if not isinstance(account, dict) or account.get("type") != "ZOHO_ACCOUNT":
            continue
        if str(account.get("primaryEmailAddress", "")).strip().lower() != email:
            continue
        addresses = account.get("emailAddress") or []
        if not any(isinstance(item, dict) and item.get("isPrimary") is True
                   and item.get("isConfirmed") is True
                   and str(item.get("mailId", "")).strip().lower() == email for item in addresses):
            continue
        account_id = str(account.get("accountId") or "")
        if account_id.isdigit() and len(account_id) <= 255:
            return account_id
    raise HTTPException(400, "Use the confirmed primary Zoho Mail address you entered, then try again.")


async def callback(request):
    """The shared callback only enters here for a session that began registration."""
    flow = request.session.pop("signup_flow", None)
    try:
        if (not settings.public_signup_enabled or not flow or flow["expires"] < time.time()
                or not secrets.compare_digest(flow["state"].encode(), request.query_params.get("state","").encode())):
            raise HTTPException(400, "This connection request expired or changed. Please start again.")
        code = request.query_params.get("code")
        if not code or request.query_params.get("error"):
            raise HTTPException(400, "Zoho authorization was cancelled. No workspace was created.")
        accounts, access, refresh, expires = await zoho_mail.exchange_zoho_code(code, verifier=flow["verifier"])
        account = confirmed_account(accounts, flow["email"])
        if not refresh:
            raise HTTPException(400, "Zoho did not grant offline access. Reconnect and allow access.")
        if directory.operator(flow["email"]):
            raise HTTPException(403, "Sign in with your administrator account and open Workspaces.")
        request.session["signup_ticket"] = await run_in_threadpool(
            signup.stage, flow["company"], flow["email"], account, access, refresh, expires
        )
        _cleanup_needed.set()
        request.session["signup_csrf"] = secrets.token_urlsafe(32)
    except HTTPException as error:
        request.session["signup_error"] = error.detail
        if flow:
            request.session["signup_retry"] = dict(email=flow["email"], company=flow["company"])
    return RedirectResponse("/signup", status_code=303)


@router.post("/api/signup/complete")
async def complete(body: Complete, request: Request):
    check_request(request)
    if not body.consent:
        raise HTTPException(400, "Confirm mailbox sync and AI processing before continuing.")
    ticket = request.session.get("signup_ticket")
    proof = await run_in_threadpool(signup.describe, ticket)
    if not proof:
        raise HTTPException(409, "Connect your Zoho mailbox again to continue.")
    password = body.password.get_secret_value()
    if not 1 <= len(password) <= 200 or (not proof["existing"] and len(password) < MIN_LENGTH):
        raise HTTPException(400, f"Choose a password with {MIN_LENGTH} to 200 characters.")
    user = await run_in_threadpool(verify_login, proof["email"], password, allow_new=not proof["existing"])
    user, space = await run_in_threadpool(signup.provision, ticket, proof["email"], user, password)
    sign_in_as(request, user, space.id)
    start_workspace = getattr(request.app.state, "start_workspace", None)
    if start_workspace:
        start_workspace(space)
    return {"workspace": space.name, "email": user.email, "connected": True}
