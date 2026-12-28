from app.db.database import database_url


def test_neon_url_selects_psycopg_and_preserves_tls():
    url = database_url("postgresql://test:private@example.test/db?sslmode=require&channel_binding=require")
    assert url.drivername == "postgresql+psycopg"
    assert url.query == {"sslmode": "require", "channel_binding": "require"}
    assert url.password == "private"


def test_sqlite_and_explicit_drivers_are_preserved():
    assert database_url("sqlite://").drivername == "sqlite"
    assert database_url("postgresql+psycopg://test@example.test/db").drivername == "postgresql+psycopg"
