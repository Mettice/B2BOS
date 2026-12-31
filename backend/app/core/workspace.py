"""Trusted request / worker context and per-company process state."""
import asyncio
import os
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from threading import Event
from uuid import uuid4

from app.core.config import settings

PRIMARY = "primary"


@dataclass(frozen=True)
class Workspace:
    id: str
    name: str
    addresses: tuple[str, ...]


def primary():
    addresses = os.getenv("COMPANY_EMAIL_ADDRESSES", "")
    return Workspace(PRIMARY, settings.COMPANY_NAME or "European Sales",
                     tuple(a.strip().lower() for a in addresses.split(",") if a.strip()))


_active = ContextVar("workspace", default=None)


def current():
    # Standalone scripts written before workspaces operate on the original company.
    return _active.get() or primary()


@contextmanager
def use_workspace(workspace):
    token = _active.set(workspace)
    try:
        yield
    finally:
        _active.reset(token)


@dataclass
class Runtime:
    revision: str = field(default_factory=lambda: uuid4().hex)
    outbox_pending: Event = field(default_factory=Event)
    ingest: asyncio.Lock = field(default_factory=asyncio.Lock)
    threads: asyncio.Lock = field(default_factory=asyncio.Lock)
    drafts: asyncio.Lock = field(default_factory=asyncio.Lock)
    draft_problem: str = ""
    reading: dict | None = None
    catalog_problem: str = ""
    catalog_task: asyncio.Task | None = None
    running: int = 0
    last_finished: datetime | None = None
    last_failed: bool = False
    paused: bool = False
    interval: float | None = None


@lru_cache(maxsize=None)
def _runtime(workspace_id):
    return Runtime()


def runtime():
    return _runtime(current().id)


def sync_interval():
    value = runtime().interval
    return settings.EMAIL_SYNC_INTERVAL_MINUTES if value is None else value
