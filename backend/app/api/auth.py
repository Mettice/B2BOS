"""Sign in and sign out. Every page needs a login unless it is in OPEN."""
import html
import time
from hashlib import sha256
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.passwords import NOBODY, password_matches
from app.repositories.user_repository import get_user_by_email
from app.repositories import workspace_repository as directory
from app.core.workspace import PRIMARY, use_workspace
from app.services.usage_service import can_view_usage


PAGE = Path(__file__).parent.parent / "static" / "login.html"
OPEN = {"/login", "/api/login", "/health", "/signup", "/api/signup",
        "/api/signup/start", "/api/signup/complete", "/api/signup/cancel"}
OPEN_FOLDER = "/inbox/fonts/"

MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60

# Email address -> times of the recent wrong passwords.
_failures: dict[str, list[float]] = {}

router = APIRouter()


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)
    invitation: str | None = Field(default=None, max_length=100)


def scoped_page(page, request):
    content = page.read_text(encoding="utf-8")
    scope = getattr(request.state, "scope", "")
    return HTMLResponse(content.replace('data-scope=""', f'data-scope="{scope}"', 1))


def require_owner(request: Request):
    if request.state.role != "owner":
        raise HTTPException(403, "Only a workspace owner can perform this action.")


def add_login(app: FastAPI) -> None:
    """Close the whole app. Add SessionMiddleware after calling this."""
    @app.middleware("http")
    async def require_login(request: Request, call_next):
        path = request.url.path

        signup_callback = path == "/auth/zoho/callback" and "signup_flow" in request.session
        if path not in OPEN and not path.startswith(OPEN_FOLDER) and not signup_callback:
            grant = await run_in_threadpool(directory.resolve, request.session)
            if grant is None:
                if "text/html" in request.headers.get("accept", ""):
                    return RedirectResponse("/login", status_code=303)

                return JSONResponse(
                    {"detail": "Please sign in"}, status_code=401
                )

            workspace, request.state.email, request.state.role = grant
            request.state.workspace = workspace
            identity = f"{workspace.id}:{request.session['user_id']}:{request.session['identity']}"
            scope = request.state.scope = sha256(identity.encode()).hexdigest()[:32]
            supplied = request.headers.get("x-workspace-scope") or request.query_params.get("scope")
            mutating = request.method not in {"GET", "HEAD", "OPTIONS"} and path != "/api/logout"
            if (supplied or mutating) and supplied != scope:
                return JSONResponse({"detail": "Workspace changed. Reload this page.", "scope_changed": True},
                                    status_code=409, headers={"Cache-Control": "no-store"})
            with use_workspace(workspace):
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"

        if not path.startswith(OPEN_FOLDER):
            response.headers["Cache-Control"] = "no-store"

        return response

    app.include_router(router)


def _recent_failures(email: str) -> list[float]:
    limit = time.monotonic() - WINDOW_SECONDS

    if len(_failures) > 1000:
        for known in [k for k, t in _failures.items() if t[-1] < limit]:
            del _failures[known]

    return [moment for moment in _failures.get(email, []) if moment > limit]


def sign_in_as(request, user, key):
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["session_version"] = user.session_version
    request.session["workspace"] = key
    request.session["identity"] = user.created_at.isoformat()


def verify_login(email, password, *, allow_new=False):
    failures = _recent_failures(email)
    if len(failures) >= MAX_FAILURES:
        raise HTTPException(429, "Too many wrong passwords. Try again in 15 minutes.")
    user = get_user_by_email(email)
    valid = password_matches(password, user.password_hash if user else NOBODY)
    if user is None and allow_new:
        return None
    if not valid or user is None:
        _failures[email] = failures + [time.monotonic()]
        raise HTTPException(401, "The email or password is wrong.")
    _failures.pop(email, None)
    return user


@router.get("/login")
def login_page():
    page = PAGE.read_text(encoding="utf-8")

    return HTMLResponse(
        page.replace("{{APP_NAME}}", html.escape(settings.APP_NAME))
            .replace("{{SIGNUP_VISIBILITY}}", "" if settings.public_signup_enabled else "hidden")
    )


@router.post("/api/login")
def login(body: Login, request: Request) -> dict:
    email = body.email.strip().lower()
    user = verify_login(email, body.password, allow_new=bool(body.invitation))
    key = None
    if body.invitation:
        user, key = directory.accept(body.invitation, email, body.password, user)

    spaces = directory.memberships(user.id)
    if not spaces:
        raise HTTPException(403, "You have no workspace access. Ask a company owner for an invitation.")
    if key is None:
        key = PRIMARY if any(s.id == PRIMARY for s, _ in spaces) else spaces[0][0].id
    sign_in_as(request, user, key)

    return {"status": "signed in"}


@router.post("/api/logout")
def logout(request: Request) -> dict:
    request.session.clear()

    return {"status": "signed out"}


@router.get("/api/me")
def me(request: Request) -> dict:
    profile = {"email": request.state.email, "workspace": request.state.workspace.name,
               "role": request.state.role, "scope": request.state.scope}
    if can_view_usage(request.state.email, request.state.role):
        profile["can_view_usage"] = True
    return profile
