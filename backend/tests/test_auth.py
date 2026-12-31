"""Login tests. They start the whole app with an empty database.

Run from backend/:  python -m pytest tests/test_auth.py
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import users
from app.api import auth
from app.core.config import check_session_secret
from app.core.passwords import hash_password, password_matches
from app.db.models import Base
from app.repositories import user_repository


EMAIL, PASSWORD = "anna@example.com", "a long test password"


@pytest.fixture
def client(monkeypatch):
    from app.main import app

    engine = create_engine(
        "sqlite://", poolclass=StaticPool,
        connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    monkeypatch.setattr(
        user_repository, "SessionLocal", sessionmaker(bind=engine)
    )
    auth._failures.clear()
    user_repository.save_user(EMAIL, hash_password(PASSWORD))

    # Without "with", the background sync does not start.
    return TestClient(app, follow_redirects=False)


def sign_in(client, email=EMAIL, password=PASSWORD):
    return client.post(
        "/api/login", json={"email": email, "password": password}
    )


def test_every_address_needs_a_login(client):
    """Also catches a new address that somebody forgets to protect."""
    from app.main import app

    open_paths = set()

    for path, methods in _addresses(app):
        for method in methods:
            answer = client.request(method, path.replace("{", "").replace("}", ""))

            if answer.status_code != 401:
                open_paths.add(path)

    assert open_paths == {
        "/login", "/api/login", "/health", "/inbox/fonts/{name}",
        "/signup", "/api/signup", "/api/signup/start", "/api/signup/complete", "/api/signup/cancel"
    }


def _addresses(app: FastAPI):
    paths = app.openapi()["paths"]
    found = [(path, [m.upper() for m in paths[path]]) for path in paths]

    return found + [("/docs", ["GET"]), ("/openapi.json", ["GET"])]


def test_a_browser_is_sent_to_the_login_page(client):
    answer = client.get("/inbox", headers={"accept": "text/html"})

    assert answer.status_code == 303
    assert answer.headers["location"] == "/login"
    assert "Sign in" in client.get("/login").text


def test_signing_in_and_out(client):
    assert sign_in(client, "Anna@Example.com ").status_code == 200
    assert client.get("/api/me").json()["email"] == EMAIL
    assert client.get("/inbox").status_code == 200

    client.post("/api/logout")

    assert client.get("/api/me").status_code == 401


def test_a_wrong_password_and_an_unknown_email_look_the_same(client):
    wrong = sign_in(client, password="wrong")
    unknown = sign_in(client, email="nobody@example.com")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_guessing_is_stopped(client):
    for _ in range(auth.MAX_FAILURES):
        sign_in(client, password="wrong")

    assert sign_in(client).status_code == 429


def test_a_new_password_ends_old_logins(client):
    sign_in(client)
    user_repository.save_user(EMAIL, hash_password("another long password"))

    assert client.get("/api/me").status_code == 401


def test_a_removed_user_is_out_at_once(client):
    sign_in(client)
    user_repository.delete_user(EMAIL)

    assert client.get("/api/me").status_code == 401


def test_a_changed_cookie_is_refused(client):
    sign_in(client)
    cookie = client.cookies["desk_session"]
    client.cookies.clear()
    client.cookies["desk_session"] = "x" + cookie[1:]

    assert client.get("/api/me").status_code == 401


def test_the_password_is_not_stored_as_text():
    stored = hash_password(PASSWORD)

    assert PASSWORD not in stored and stored != hash_password(PASSWORD)
    assert password_matches(PASSWORD, stored)


def test_the_command_refuses_a_short_password(monkeypatch):
    monkeypatch.setattr(users, "getpass", lambda _: "short")

    assert "Too short" in users.add(EMAIL)


def test_a_weak_session_secret_stops_the_app():
    with pytest.raises(RuntimeError):
        check_session_secret("x")
