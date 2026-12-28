"""First-account setup uses existing auth code and isolated synthetic storage."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.passwords import password_matches
from app.db.models import UserRecord

MODULE_PATH = Path(__file__).resolve().parents[2] / "tools" / "render_login_setup.py"
spec = importlib.util.spec_from_file_location("render_login_setup", MODULE_PATH)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)

EMAIL = "first-admin@example.test"
PASSWORD = "a long synthetic password"


def test_generated_settings_use_the_existing_password_format():
    settings = setup.build_settings("  FIRST-ADMIN@example.test ", PASSWORD, PASSWORD)
    assert settings["INITIAL_ADMIN_EMAIL"] == EMAIL
    assert password_matches(PASSWORD, settings["INITIAL_ADMIN_PASSWORD_HASH"])
    assert PASSWORD not in settings.values()


@pytest.mark.parametrize("email,password,confirmation", [
    ("not-an-email", PASSWORD, PASSWORD),
    (EMAIL, "short", "short"),
    (EMAIL, PASSWORD, "different password"),
])
def test_invalid_input_is_refused(email, password, confirmation):
    with pytest.raises(ValueError):
        setup.build_settings(email, password, confirmation)


def test_start_command_creates_first_user_without_resetting_existing_accounts(tmp_path):
    database = tmp_path / "bootstrap.sqlite"
    settings = setup.build_settings(EMAIL, PASSWORD, PASSWORD)
    environment = {
        **os.environ,
        **settings,
        "DATABASE_URL": "sqlite:///" + database.as_posix(),
        "PYTHON_DOTENV_DISABLED": "1",
    }
    # Execute only the bootstrap Python, never Uvicorn or the mail-sync lifespan.
    python_code = setup.START_COMMAND.split('python -c "', 1)[1].split('" && ', 1)[0]
    backend = MODULE_PATH.parents[1] / "backend"
    first = subprocess.run([sys.executable, "-c", python_code], cwd=backend, env=environment, capture_output=True, text=True)
    assert first.returncode == 0
    assert not first.stdout
    assert settings["INITIAL_ADMIN_PASSWORD_HASH"] not in first.stdout + first.stderr

    engine = create_engine(environment["DATABASE_URL"])
    factory = sessionmaker(bind=engine)
    with factory() as db:
        user = db.query(UserRecord).one()
        assert user.email == EMAIL
        assert password_matches(PASSWORD, user.password_hash)
        assert user.session_version == 1

    changed = setup.build_settings("second-admin@example.test", "another synthetic password", "another synthetic password")
    second = subprocess.run([sys.executable, "-c", python_code], cwd=backend, env={**environment, **changed}, capture_output=True, text=True)
    assert second.returncode == 0
    with factory() as db:
        user = db.query(UserRecord).one()
        assert user.email == EMAIL
        assert password_matches(PASSWORD, user.password_hash)
        assert user.session_version == 1
    engine.dispose()
