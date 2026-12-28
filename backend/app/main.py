from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from app.integrations.zoho.zoho_mail import generate_oauth_url
from starlette.middleware.sessions import SessionMiddleware
from app.core.config import check_session_secret, settings
from fastapi import Request, HTTPException
import httpx
from app.db.models import ZohoToken, Email
from app.db.database import Base, engine
from app.core.security import encrypt_token
from app.db.database import SessionLocal
from datetime import datetime, timedelta, timezone
from app.db.models import EmailClassificationRecord
import asyncio
from contextlib import asynccontextmanager
from app.api.auth import add_login
from app.api.catalog import router as catalog_router
from app.api.deals import router as deals_router
from app.api.inbox import router as inbox_router
from app.api.prices import router as prices_router
from app.api.outbox import router as outbox_router
from app.services.outbox_service import recover_interrupted_jobs, run_outbox_forever
from app.services.message_direction import check_company_addresses
from app.services.sync_scheduler import (
    run_email_sync_forever,
    sync_all_accounts
)







@asynccontextmanager
async def lifespan(app: FastAPI):
    recover_interrupted_jobs()
    outbox_task = asyncio.create_task(run_outbox_forever())
    sync_task = asyncio.create_task(run_email_sync_forever())
    try:
        yield
    finally:
        sync_task.cancel()
        outbox_task.cancel()
        await asyncio.gather(sync_task,outbox_task,return_exceptions=True)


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


@app.get('/')
def home():
    return RedirectResponse(url="/inbox")


@app.get("/health")
def health_check():
    return {"status": "running"}

@app.get("/sync/settings")
def get_sync_settings():
    return {
        "interval_minutes": settings.EMAIL_SYNC_INTERVAL_MINUTES
    }


@app.put("/sync/settings")
def update_sync_settings(interval_minutes: float):
    # Changes the interval until the app restarts.
    # Set EMAIL_SYNC_INTERVAL_MINUTES in .env to keep it.
    if interval_minutes < 0 or interval_minutes > 24 * 60:
        raise HTTPException(
            status_code=400,
            detail="Interval must be between 0 and 1440 minutes"
        )

    settings.EMAIL_SYNC_INTERVAL_MINUTES = interval_minutes

    return {"interval_minutes": interval_minutes}


@app.post("/sync/run")
async def run_sync_now():
    return await sync_all_accounts()


@app.get("/auth/zoho")
def authorize_zoho(request:Request):
    authorization_url, state = generate_oauth_url()
    request.session["oauth_state"] = state
    return RedirectResponse(url=authorization_url)
    

@app.get("/auth/zoho/callback")
async def zoho_callback(request: Request):

    returned_state = request.query_params.get("state")

    saved_state = request.session.pop("oauth_state", None)


    if not returned_state or returned_state != saved_state:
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

    token_url = f"{settings.ZOHO_ACCOUNTS_URL}/oauth/v2/token"

    token_data = {
        "code": code,
        "client_id": settings.ZOHO_CLIENT_ID,
        "client_secret": settings.ZOHO_CLIENT_SECRET,
        "redirect_uri": settings.ZOHO_REDIRECT_URI,
        "grant_type": "authorization_code"
    }

    async with httpx.AsyncClient() as client:
        response = await client.post(
            token_url,
            data=token_data
        )

    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Zoho token exchange failed"
        )

    token_response = response.json()

    if "access_token" not in token_response:
        raise HTTPException(
            status_code=502,
            detail="Zoho did not return an access token"
        )
    access_token = token_response["access_token"]
    refresh_token = token_response.get("refresh_token")
    expires_in = token_response.get("expires_in")

    async with httpx.AsyncClient() as client:
        account_response = await client.get(
            f"{settings.ZOHO_API_BASE_URL}/api/accounts",
            headers={
                "Authorization": f"Zoho-oauthtoken {access_token}"
            }
        )

    if account_response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Failed to retrieve Zoho account"
        )

    accounts = account_response.json().get("data", [])

    if not accounts:
        raise HTTPException(
            status_code=502,
            detail="No Zoho account found"
        )

    account_id = str(accounts[0]["accountId"])

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(seconds=int(expires_in))
    ).replace(tzinfo=None)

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

    return {
        "message": "Zoho account connected successfully",
        "account_id": account_id
    }
