"""Create missing application tables, using the direct URL for schema setup."""
import os
from pathlib import Path
import sys

from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect

root = Path(__file__).resolve().parents[1]
values = dotenv_values(root / ".env.local")
os.environ["DATABASE_URL"] = os.getenv("DATABASE_URL_UNPOOLED") or values.get("DATABASE_URL_UNPOOLED") or os.environ.get("DATABASE_URL", "")
if not os.environ["DATABASE_URL"]:
    raise SystemExit("No database URL configured")
sys.path.insert(0, str(root / "backend"))
from app.db.database import Base, database_url
import app.db.models

engine = create_engine(database_url(os.environ["DATABASE_URL"]), pool_pre_ping=True)
Base.metadata.create_all(bind=engine)
print(f"Database schema ready: {len(inspect(engine).get_table_names())} tables. Existing rows preserved.")
engine.dispose()
