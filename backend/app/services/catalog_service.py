"""The catalog in use: reading a new one, and checking what we carry."""
import asyncio
from app.core.workspace import runtime
import logging

from app.repositories.catalog_repository import (
    get_catalog_info,
    list_catalog_products,
    list_catalog_rows,
    replace_catalog
)
from app.repositories.deal_fact_repository import get_facts_with_dates
from app.repositories.draft_repository import (
    get_latest_draft,
    list_business_threads
)
from app.repositories.price_repository import list_prices
from app.services.catalog_matcher import CatalogMatcher, simple_words
from app.services.catalog_reader import (
    CatalogError,
    open_catalog,
    read_pages
)
from app.services.conversation_service import load_conversation


logger = logging.getLogger(__name__)

MAX_ASKED = 40

# One reading at a time. Until it is finished the old catalog is used.


def get_reading() -> dict:
    return {"reading": runtime().reading, "problem": runtime().catalog_problem}


async def start_reading(name: str, content: bytes) -> None:

    if runtime().reading:
        raise CatalogError("A catalog is being read right now")

    runtime().reading, runtime().catalog_problem = {"done": 0, "pages": 0}, ""

    try:
        # Opening a large PDF takes seconds: do not block the app with it.
        pages = await asyncio.to_thread(open_catalog, content)
    except BaseException:
        runtime().reading = None
        raise

    runtime().reading = {"done": 0, "pages": len(pages)}
    runtime().catalog_task = asyncio.create_task(_read(name, content, pages))


async def _read(name: str, content: bytes, pages: list) -> None:

    def progress(done: int) -> None:
        runtime().reading["done"] = done

    try:
        result = await read_pages(pages, progress)
        replace_catalog(
            name, content, len(pages), result.products,
            result.unread_pages, result.empty_pages, result.left_out
        )
    except CatalogError as exc:
        runtime().catalog_problem = str(exc)
    except Exception as exc:
        # The import is here because the draft service uses this module.
        from app.services.draft_service import explain_problem

        runtime().catalog_problem = explain_problem(exc)
        logger.error("Catalog not read: %s", runtime().catalog_problem)
    finally:
        runtime().reading = None


def build_matcher() -> CatalogMatcher | None:
    """Our products: the catalog, the added ones and the price list."""
    if get_catalog_info() is None:
        return None

    return CatalogMatcher(list_catalog_products() + list_prices())


def asked_products(facts: list[dict]) -> list[str]:
    """What the customer named, each product once."""
    names = {}

    for fact in facts:
        name = (
            fact["value"] if fact["field"] == "product" else fact["product"]
        )

        if name and fact["stated_by"] == "customer":
            names.setdefault(frozenset(simple_words(name)), name)

    return [name for words, name in names.items() if words][:MAX_ASKED]


def find_gaps(facts: list[dict], matcher: CatalogMatcher | None) -> list[str]:
    if matcher is None:
        return []

    return [
        name for name in asked_products(facts)
        if not matcher.look_up(name)["carried"]
    ]


def check_catalog(account_id: str, thread_id: str) -> dict | None:
    """What Claude is told: only the products this customer asked for."""
    matcher = build_matcher()

    if matcher is None:
        return None

    return {
        "can_be_attached": True,
        "asked": [
            {"product": name, **matcher.look_up(name)}
            for name in asked_products(
                get_facts_with_dates(account_id, thread_id)
            )
        ]
    }


def catalog_text(catalog: dict | None) -> str:
    """Names we gave to Claude, so their sizes are not "new numbers"."""
    return "\n".join(
        name for item in (catalog or {}).get("asked", [])
        for name in item["carried"] + item["similar"]
    )


def list_wanted() -> list[dict]:
    """Products customers asked for that we do not carry yet."""
    matcher = build_matcher()

    if matcher is None:
        return []

    ignored = {
        frozenset(simple_words(row["name"])) for row in list_catalog_rows()
        if row["source"] == "ignored"
    }
    wanted = {}

    for account_id, thread_id in list_business_threads():
        draft = get_latest_draft(account_id, thread_id)

        if draft and draft.contact_type == "supplier":
            continue

        facts = get_facts_with_dates(account_id, thread_id)
        gaps = find_gaps(facts, matcher)

        if not gaps:
            continue

        conversation = load_conversation(account_id, thread_id)
        inbound = [m for m in conversation if m["direction"] == "inbound"]

        if not inbound:
            continue

        for name in gaps:
            key = frozenset(simple_words(name))

            if key in ignored:
                continue

            item = wanted.setdefault(
                key, {"name": name, "contacts": set(), "last_at": ""}
            )
            item["contacts"].add(inbound[-1]["sender"].lower())
            item["last_at"] = max(
                item["last_at"], inbound[-1]["received_at"]
            )

    return sorted(
        (
            {**item, "contacts": sorted(item["contacts"])}
            for item in wanted.values()
        ),
        key=lambda item: (len(item["contacts"]), item["last_at"]),
        reverse=True
    )
