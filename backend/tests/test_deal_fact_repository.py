from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Email
from app.repositories import deal_fact_repository as repository
from app.schemas.llm_extraction import ExtractedFact


def make_fact(amount):
    return ExtractedFact(
        field="quantity", product=None, value=f"{amount} pallets",
        amount=amount, amount_max=None, unit="pallets", currency=None,
        quote=f"{amount} pallets"
    )


def save(email_id, amounts):
    repository.save_facts(
        account_id="a", thread_id="t", email_id=email_id,
        stated_by="customer", facts=[make_fact(n) for n in amounts],
        model_used="m"
    )


@pytest.fixture(autouse=True)
def session(monkeypatch):
    """Use a database in memory with two emails, never the real one."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(repository, "SessionLocal", factory)

    with factory() as db:
        for number in (1, 2):
            db.add(Email(
                id=number, account_id="a", message_id=str(number),
                folder_id="1", thread_id="t", sender="b@example.com",
                subject="s", body="b", received_at=datetime(2026, 1, number)
            ))
        db.commit()

    return factory


def test_facts_come_back_with_the_oldest_email_first():
    save(2, [5])
    save(1, [4])

    assert [f.amount for f in repository.get_facts("a", "t")] == [4, 5]


def test_saving_an_email_twice_does_not_duplicate():
    save(1, [4])
    save(1, [4])

    assert len(repository.get_facts("a", "t")) == 1


def test_a_new_email_does_not_touch_older_facts():
    save(1, [4])
    save(2, [])

    assert len(repository.get_facts("a", "t")) == 1


def test_an_email_without_facts_is_marked_as_done(session):
    save(1, [])

    with session() as db:
        assert db.get(Email, 1).facts_extracted_at is not None
        assert db.get(Email, 2).facts_extracted_at is None