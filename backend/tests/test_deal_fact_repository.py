import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.repositories import deal_fact_repository as repository
from app.schemas.llm_extraction import ExtractedFact


SOURCES = {"m1": {"email_id": 1, "stated_by": "customer"}}


def make_fact(value, amount, message_id="m1"):
    return ExtractedFact(
        field="quantity", status="proposed", product=None,
        value=value, amount=amount, amount_max=None,
        unit="pallets", currency=None,
        message_id=message_id, quote=value
    )


@pytest.fixture(autouse=True)
def temporary_database(monkeypatch):
    """Use an empty database in memory, never the real one."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(repository, "SessionLocal", sessionmaker(bind=engine))


def test_a_fact_keeps_its_source():
    repository.replace_facts("a", "t", [make_fact("4 pallets", 4)], SOURCES, "m")

    fact = repository.get_facts("a", "t")[0]

    assert (fact.amount, fact.email_id, fact.stated_by) == (4, 1, "customer")


def test_saving_again_does_not_duplicate():
    for _ in range(2):
        repository.replace_facts(
            "a", "t", [make_fact("4 pallets", 4)], SOURCES, "m"
        )

    assert len(repository.get_facts("a", "t")) == 1


def test_other_threads_are_not_touched():
    repository.replace_facts("a", "t1", [make_fact("4 pallets", 4)], SOURCES, "m")
    repository.replace_facts("a", "t2", [], SOURCES, "m")

    assert len(repository.get_facts("a", "t1")) == 1


def test_an_error_keeps_the_old_facts():
    repository.replace_facts("a", "t", [make_fact("4 pallets", 4)], SOURCES, "m")

    with pytest.raises(KeyError):
        repository.replace_facts(
            "a", "t",
            [make_fact("5 pallets", 5), make_fact("6 pallets", 6, "unknown")],
            SOURCES, "m"
        )

    assert [f.amount for f in repository.get_facts("a", "t")] == [4]