"""Sign in and sign out. Every page needs a login unless it is in OPEN."""
import html
import time
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.passwords import NOBODY, password_matches
from app.repositories.user_repository import get_user, get_user_by_email


PAGE = Path(__file__).parent.parent / "static" / "login.html"
OPEN = {"/login", "/api/login", "/health"}
OPEN_FOLDER = "/inbox/fonts/"

MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60

# Email address -> times of the recent wrong passwords.
_failures: dict[str, list[float]] = {}

router = APIRouter()


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


def signed_in_email(request: Request) -> str | None:
    user_id = request.session.get("user_id")
    user = get_user(user_id) if user_id else None

    if (
        user is None
        or user.session_version != request.session.get("session_version")
    ):
        return None

    return user.email


def add_login(app: FastAPI) -> None:
    """Close the whole app. Add SessionMiddleware after calling this."""
    @app.middleware("http")
    async def require_login(request: Request, call_next):
        path = request.url.path

        if path not in OPEN and not path.startswith(OPEN_FOLDER):
            request.state.email = signed_in_email(request)

            if request.state.email is None:
                if "text/html" in request.headers.get("accept", ""):
                    return RedirectResponse("/login", status_code=303)

                return JSONResponse(
                    {"detail": "Please sign in"}, status_code=401
                )

        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"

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


@router.get("/login")
def login_page():
    page = PAGE.read_text(encoding="utf-8")

    return HTMLResponse(
        page.replace("{{APP_NAME}}", html.escape(settings.APP_NAME))
    )


@router.post("/api/login")
def login(body: Login, request: Request) -> dict:
    email = body.email.strip().lower()
    failures = _recent_failures(email)

    if len(failures) >= MAX_FAILURES:
        raise HTTPException(
            status_code=429,
            detail="Too many wrong passwords. Try again in 15 minutes."
        )

    user = get_user_by_email(email)

    if not password_matches(
        body.password, user.password_hash if user else NOBODY
    ) or user is None:
        _failures[email] = failures + [time.monotonic()]
        raise HTTPException(
            status_code=401, detail="The email or password is wrong."
        )

    _failures.pop(email, None)
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["session_version"] = user.session_version

    return {"status": "signed in"}


@router.post("/api/logout")
def logout(request: Request) -> dict:
    request.session.clear()

    return {"status": "signed out"}


@router.get("/api/me")
def me(request: Request) -> dict:
    return {"email": request.state.email}
