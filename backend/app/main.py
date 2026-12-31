from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from app.integrations.zoho.zoho_mail import generate_oauth_url, exchange_zoho_code
from starlette.middleware.sessions import SessionMiddleware
from app.core.config import check_session_secret, settings
from fastapi import Request, HTTPException
from app.db.models import ZohoToken
from app.db.database import Base, engine
from app.core.security import encrypt_token
from app.db.database import SessionLocal
import asyncio
from contextlib import asynccontextmanager
from app.api.auth import add_login, require_owner
from app.api import signup
from app.api.workspaces import router as workspaces_router
from app.core.workspace import current, runtime, sync_interval, use_workspace
from app.repositories.workspace_repository import initialize, claim_mailbox
from app.api.catalog import router as catalog_router
from app.api.deals import router as deals_router
from app.api.inbox import router as inbox_router
from app.api.prices import router as prices_router
from app.api.outbox import router as outbox_router
from app.api.usage import router as usage_router
from app.services.outbox_service import recover_interrupted_jobs, run_outbox_forever
from app.services.message_direction import check_company_addresses
from app.services.sync_scheduler import (
    run_email_sync_forever,
    sync_all_accounts
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks = []

    def start_workspace(company):
        # New tasks copy the active context, including tasks for a newly created company.
        with use_workspace(company):
            recover_interrupted_jobs()
            tasks.append(asyncio.create_task(run_outbox_forever()))
            tasks.append(asyncio.create_task(run_email_sync_forever()))

    app.state.start_workspace = start_workspace
    try:
        tasks.append(asyncio.create_task(signup.expire_tickets()))
        for company in initialize():
            start_workspace(company)
        yield
    finally:
        app.state.start_workspace = None
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(
    lifespan=lifespan,
    title= "B2BOS",
    description="AI POWERED BUSINESS EMAIL ASSISTANT WITH HUMAN IN THE LOOP",
    version="0.1.0",
    # The list of all addresses is only useful while developing.
    openapi_url=None if settings.ONLINE else "/openapi.json"
    )


check_session_secret(settings.SESSION_SECRET)
check_company_addresses()
Base.metadata.create_all(bind=engine)

# The session has to be added after the login: the last one runs first.
add_login(app)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SESSION_SECRET,
    session_cookie="desk_session",
    max_age=7 * 24 * 60 * 60,
    same_site="lax",
    https_only=settings.ONLINE
)

app.include_router(inbox_router)
app.include_router(prices_router)
app.include_router(deals_router)
app.include_router(catalog_router)
app.include_router(outbox_router)
app.include_router(usage_router)
app.include_router(workspaces_router)
app.include_router(signup.router)


@app.get('/')
def home():
    return RedirectResponse(url="/inbox")


@app.get("/health")
def health_check():
    return {"status": "running"}

@app.get("/sync/settings")
def get_sync_settings():
    return {
        "interval_minutes": sync_interval()
    }


@app.put("/sync/settings")
def update_sync_settings(interval_minutes: float, request: Request):
    require_owner(request)
    # Changes the interval until the app restarts.
    # Set EMAIL_SYNC_INTERVAL_MINUTES in .env to keep it.
    if not 0 <= interval_minutes <= 24 * 60:
        raise HTTPException(
            status_code=400,
            detail="Interval must be between 0 and 1440 minutes"
        )

    runtime().interval = interval_minutes

    return {"interval_minutes": interval_minutes}


@app.post("/sync/run")
async def run_sync_now():
    return await sync_all_accounts()


@app.get("/auth/zoho")
def authorize_zoho(request:Request):
    require_owner(request)
    signup.cancel_flow(request.session)
    authorization_url, state = generate_oauth_url()
    request.session["oauth_state"] = state
    request.session["oauth_workspace"] = current().id
    return RedirectResponse(url=authorization_url)
    

@app.get("/auth/zoho/callback")
async def zoho_callback(request: Request):
    if "signup_flow" in request.session:
        return await signup.callback(request)
    require_owner(request)

    returned_state = request.query_params.get("state")

    saved_state = request.session.pop("oauth_state", None)


    if (request.session.pop("oauth_workspace", None) != current().id
            or not returned_state or returned_state != saved_state):
        raise HTTPException(
            status_code=400,
            detail="Invalid OAuth state"
        )

    code = request.query_params.get("code")

    if not code:
        raise HTTPException(
            status_code=400,
            detail="Authorization code missing"
        )

    accounts, access_token, refresh_token, expires_at = await exchange_zoho_code(code)
    account = next((a for a in accounts if (a.get("primaryEmailAddress") or "").lower()
                    in current().addresses), None)
    if account is None:
        raise HTTPException(400, "Zoho mailbox does not match this workspace's email addresses.")
    account_id = str(account["accountId"])

    if refresh_token:
        claim_mailbox(account_id)
    with SessionLocal() as db:

        existing_token = db.query(ZohoToken).filter_by(
            account_id=account_id
        ).first()

        if existing_token:
            existing_token.access_token = encrypt_token(access_token)
            existing_token.expires_at = expires_at

            if refresh_token:
                existing_token.refresh_token = encrypt_token(refresh_token)

        else:
            if not refresh_token:
                raise HTTPException(
                    status_code=400,
                    detail="No refresh token received"
                )

            new_token = ZohoToken(
                account_id=account_id,
                access_token=encrypt_token(access_token),
                refresh_token=encrypt_token(refresh_token),
                expires_at=expires_at
            )

            db.add(new_token)

        db.commit()

    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/workspaces?connected=1", status_code=303)
    return {
        "message": "Zoho account connected successfully",
        "account_id": account_id
    }
