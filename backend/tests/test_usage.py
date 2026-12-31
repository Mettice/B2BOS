"""Isolated workspace metering. No provider, mailbox or paid AI calls."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.passwords import hash_password
from app.db.database import Base, review_revision
from app.db.models import Email, EmailClassificationRecord
from app.repositories import user_repository
from app.services import neon_usage as neon, sync_scheduler as scheduler, usage_service as usage


@pytest.fixture(autouse=True)
def config(monkeypatch):
    for name in ("NEON_PROJECT_ID", "NEON_USAGE_API_KEY", "NEON_COMPUTE_LIMIT_HOURS",
                 "NEON_TRANSFER_LIMIT_GB", "USAGE_PAUSE_AUTO_SYNC_PERCENT",
                 "USAGE_ADMIN_EMAIL", "INITIAL_ADMIN_EMAIL", "WORKSPACE_ADMIN_EMAIL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(neon, "_sample", None)
    monkeypatch.setattr(neon, "_last_warning", None)
    monkeypatch.setattr(neon, "_expires", 0)


@pytest.fixture
def local(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    monkeypatch.setattr(usage, "engine", engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(user_repository, "SessionLocal", factory)
    yield factory
    engine.dispose()


def test_owner_only_report(local, monkeypatch):
    from app.main import app

    client = TestClient(app, follow_redirects=False)
    endpoints = ["/usage", "/api/usage", "/api/usage/alerts"]
    for url in endpoints:
        assert client.get(url).status_code == 401
    password = "temporary test account"
    email = "owner@example.test"
    user_repository.save_user(email, hash_password(password))
    assert client.post("/api/login", json=dict(email=email, password=password)).is_success
    assert "can_view_usage" not in client.get("/api/me").json()
    for url in endpoints:
        assert client.get(url).status_code == 403
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", email.upper())
    assert client.get("/api/me").json()["can_view_usage"]
    for url in endpoints:
        response = client.get(url)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    report = client.get("/api/usage").json()
    assert report["neon"]["state"] == "unconfigured"
    assert report["neon"]["transfer"]["value"] is None
    assert report["ai"] == [] and report["database_bytes"] > 0
    monkeypatch.setenv("USAGE_ADMIN_EMAIL", "other@example.test")
    assert client.get("/api/usage").status_code == 403


def test_usage_counts_only_metadata_and_current_month(local):
    with local() as db:
        db.add(Email(account_id="one", message_id="new", folder_id="in",
                     sender="private", subject="private", body="private"*1000))
        db.add(Email(account_id="one", message_id="old", folder_id="in", sender="private",
                     subject="private", body="private", created_at=datetime(2001, 1, 1)))
        db.flush()
        db.add(EmailClassificationRecord(email_id=1, category="other", intent="private",
                                        priority="low", requires_response=False,
                                        summary="private", model_used="demo"))
        db.commit()
    queries = []
    event.listen(usage.engine, "before_cursor_execute", lambda c, cursor, statement, *a: queries.append(statement))
    marker = review_revision()
    response = SimpleNamespace(model="claude-sonnet-5-6", content="private",
                               usage=SimpleNamespace(input_tokens=5000, output_tokens=2000))
    asyncio.run(usage.record_ai_usage("chat", response))
    response.model = "unknown"
    asyncio.run(usage.record_ai_usage("chat", response))
    response.model = "claude-haiku-4-5-20251001"
    response.usage.cache_read_input_tokens = 10
    response.usage.cache_creation_input_tokens = 100
    response.usage.cache_creation = SimpleNamespace(ephemeral_1h_input_tokens=20)
    asyncio.run(usage.record_ai_usage("draft", response))
    report = usage.workspace_usage()
    assert report["days"][-1]["imports"] == 1
    assert report["days"][-1]["classifications"] == 1
    assert report["days"][-1]["calls"] == 3
    assert sum(day["imports"] for day in report["days"]) == 1
    assert "private" not in str(report)
    assert not any("emails.body" in q or "emails.sender" in q for q in queries)
    assert report["ai"][0] == dict(operation="chat", calls=2, tokens=14000, cost_usd=None, priced=1)
    assert report["ai"][1]["tokens"] == 7110
    assert report["ai"][1]["cost_usd"] == pytest.approx(.015141)
    assert review_revision() == marker


def test_metering_failure_does_not_repeat_or_lose_reply(monkeypatch, caplog):
    from app.services import scan_reader

    monkeypatch.setattr(usage, "_insert", Mock(side_effect=RuntimeError("private")))
    create = AsyncMock(return_value=SimpleNamespace(
        model="claude-sonnet-5-6", usage=SimpleNamespace(input_tokens=10, output_tokens=12),
        content=[SimpleNamespace(type="text", text="synthetic")], stop_reason="end_turn"))
    monkeypatch.setattr(scan_reader.client.messages, "create", create)
    assert asyncio.run(scan_reader.read_scan(b"test", "image/png")) == "synthetic"
    create.assert_awaited_once()
    assert "metering failed" in caplog.text and "private" not in caplog.text


def fake_project(monkeypatch, percent, compute=0):
    monkeypatch.setenv("NEON_PROJECT_ID", "example-id")
    monkeypatch.setenv("NEON_USAGE_API_KEY", "secret-for-test")
    now = datetime.now(timezone.utc)
    project = dict(data_transfer_bytes=percent * 50_000_000, compute_time_seconds=compute * 3600,
                   consumption_period_start=(now-timedelta(days=5)).isoformat(),
                   consumption_period_end=(now+timedelta(days=5)).isoformat(),
                   private_value="private")
    get = Mock(return_value=Mock(json=lambda: {"project": project}))
    monkeypatch.setattr(neon.httpx, "get", get)
    return get


@pytest.mark.parametrize("percent, level", [(0,0), (49,0), (50,50), (74,50), (75,75),
                                             (89,75), (90,90), (125,100)])
def test_cached_thresholds(monkeypatch, percent, level):
    get = fake_project(monkeypatch, percent)
    report = neon.project_usage()
    assert report["transfer"]["level"] == level
    assert report["transfer"]["percent"] == pytest.approx(percent)
    assert not report["paused"]
    assert neon.project_usage() == report
    get.assert_called_once()
    assert get.call_args.args[0] == "https://console.neon.tech/api/v2/projects/example-id"
    assert "secret-for-test" not in str(report) and "private" not in str(report)
    monkeypatch.setenv("USAGE_PAUSE_AUTO_SYNC_PERCENT", "90")
    assert neon.project_usage()["paused"] == (percent >= 90)


def test_failed_refresh_reset_and_missing_counters(monkeypatch):
    get = fake_project(monkeypatch, 25, compute=96)
    monkeypatch.setenv("USAGE_PAUSE_AUTO_SYNC_PERCENT", "90")
    assert neon.project_usage()["paused"]
    monkeypatch.setattr(neon, "_expires", 0)
    get.side_effect = httpx.ConnectError("unavailable")
    stale = neon.project_usage()
    assert stale["state"] == "stale" and stale["paused"]
    neon._sample["resets_at"] = "2001-01-01T00:00:00+00:00"
    unknown = neon.project_usage()
    assert unknown["state"] == "unavailable" and not unknown["paused"]
    assert unknown["compute"]["percent"] is None and get.call_count == 3
    assert neon.project_usage() == unknown and get.call_count == 3
    monkeypatch.setattr(neon, "_expires", 0)
    get.side_effect = None
    get.return_value.json = lambda: {"project": {}}
    assert neon.project_usage()["state"] == "unavailable"
    monkeypatch.setattr(neon, "_expires", 0)
    fake_project(monkeypatch, 12)
    assert neon.project_usage()["state"] == "ok" and not neon.project_usage()["paused"]


def test_pause_only_affects_scheduled_sync(monkeypatch):
    class Step(Exception):
        pass

    monkeypatch.setattr(scheduler.settings, "EMAIL_SYNC_INTERVAL_MINUTES", 15)
    monkeypatch.setattr(scheduler.runtime(), "paused", False)
    monkeypatch.setattr(scheduler.runtime(), "last_finished", None)
    monkeypatch.setattr(scheduler.runtime(), "last_failed", False)
    monkeypatch.setattr(scheduler, "project_usage", Mock(side_effect=[{"paused":True},{"paused":False}]))
    run = AsyncMock(return_value={})
    monkeypatch.setattr(scheduler, "_sync_all_accounts", run)
    monkeypatch.setattr(scheduler.asyncio, "sleep", AsyncMock(side_effect=Step))
    with pytest.raises(Step):
        asyncio.run(scheduler.run_email_sync_forever())
    run.assert_not_called()
    assert scheduler.sync_progress()["paused_for_usage"]
    asyncio.run(scheduler.sync_all_accounts())
    run.assert_awaited_once()
    with pytest.raises(Step):
        asyncio.run(scheduler.run_email_sync_forever())
    assert run.await_count == 2 and not scheduler.sync_progress()["paused_for_usage"]
