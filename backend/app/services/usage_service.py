"""Workspace usage. Query totals in SQL so this view never downloads message bodies."""
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, literal, select, text, union_all

from app.db.database import engine, company_engine
from app.core.workspace import PRIMARY, current
from app.db.models import AIUsageRecord, Email, EmailClassificationRecord, ReplyDraftRecord


log = logging.getLogger(__name__)


def can_view_usage(email, role=None):
    if current().id != PRIMARY:
        return role == "owner"
    owner = (os.getenv("USAGE_ADMIN_EMAIL") or os.getenv("WORKSPACE_ADMIN_EMAIL")
             or os.getenv("INITIAL_ADMIN_EMAIL") or "").strip()
    return bool(owner and email and owner.casefold() == email.strip().casefold())


# Direct Claude API standard USD per million tokens, Dec 2026.
# Input, output, cache hits, 5-minute writes, 1-hour writes. Keep unknown prices null.
_RATES = {
    "claude-haiku-4-5-20251001": (1, 5, 0.1, 1.25, 2),
    "claude-haiku-4-5": (1, 5, 0.1, 1.25, 2),
    "claude-sonnet-5-6": (2, 10, 0.1, 2.5, 4),
}


def _insert(values):
    # A metering write must not trigger the inbox's SessionLocal revision listener.
    with company_engine(engine, current().id).begin() as conn:
        conn.execute(AIUsageRecord.__table__.insert(), values)


async def record_ai_usage(operation, response):
    """Best effort. An analytics failure must never trigger a second paid request."""
    try:
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        model = str(getattr(response, "model", None) or "unknown")[:100]
        inputs, outputs = int(usage.input_tokens), int(usage.output_tokens)
        hits = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        writes = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        cache = getattr(usage, "cache_creation", None)
        long_writes = int(getattr(cache, "ephemeral_1h_input_tokens", 0) or 0)
        counters = (inputs, outputs, hits, writes - long_writes, long_writes)
        if min(counters) < 0:
            return
        cost = None
        if model in _RATES:
            cost = sum(n * rate for n, rate in zip(counters, _RATES[model])) / 1e6
        await asyncio.to_thread(_insert, dict(
            recorded_at=datetime.now(timezone.utc).replace(tzinfo=None),
            operation=operation, model=model, input_tokens=inputs, output_tokens=outputs,
            cache_reads=hits, cache_writes=writes, estimated_usd=cost,
        ))
    except Exception as exc:
        log.warning("AI metering failed (%s)", type(exc).__name__)


def _size(conn):
    if conn.dialect.name == "postgresql":
        schema = "public" if current().id == PRIMARY else "company_" + current().id
        return int(conn.scalar(text("""
            select coalesce(sum(pg_total_relation_size(c.oid)), 0)
            from pg_class c join pg_namespace n on c.relnamespace = n.oid
            where n.nspname = :schema and c.relkind = 'r'
        """), {"schema":schema}))
    if conn.dialect.name == "sqlite":
        return conn.scalar(text("pragma page_count")) * conn.scalar(text("pragma page_size"))
    return None


def _activity(conn, start, end):
    a = AIUsageRecord
    counts = {
        "imports": Email.created_at,
        "classifications": EmailClassificationRecord.classified_at,
        "drafts": ReplyDraftRecord.created_at,
        "calls": a.recorded_at,
    }
    queries = []
    for metric, stamp in counts.items():
        day = func.date(stamp)
        queries.append(select(day, func.count(), literal(metric)).where(
            stamp >= start, stamp < end
        ).group_by(day))
    days = {(start + timedelta(days=n)).date().isoformat(): dict.fromkeys(counts, 0)
            for n in range((end - start).days)}
    for day, count, metric in conn.execute(union_all(*queries)):
        days[str(day)][metric] = count
    return [{"day": day, **values} for day, values in days.items()]


def _ai_totals(conn, start, end):
    a = AIUsageRecord
    tokens = a.input_tokens + a.output_tokens + a.cache_reads + a.cache_writes
    query = select(
        a.operation, func.count(), func.sum(tokens),
        func.count(a.estimated_usd), func.sum(a.estimated_usd),
    ).where(a.recorded_at >= start, a.recorded_at < end).group_by(
        a.operation
    ).order_by(func.sum(tokens).desc(), a.operation)
    return [dict(operation=op, calls=count, tokens=total, priced=priced,
                 cost_usd=cost if priced == count else None)
            for op, count, total, priced, cost in conn.execute(query)]


def workspace_usage():
    now = datetime.now(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    start = today.replace(day=1)
    end = today + timedelta(days=1)
    with company_engine(engine, current().id).connect() as conn:
        return dict(as_of=now.isoformat(), database_bytes=_size(conn),
                    days=_activity(conn, start, end), ai=_ai_totals(conn, start, end))
