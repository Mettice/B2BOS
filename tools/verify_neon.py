"""Exercise the real app on Neon in a disposable schema; no mail/model calls."""
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import uuid

import httpx
from dotenv import dotenv_values
from openpyxl import Workbook
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

root = Path(__file__).resolve().parents[1]
values = dotenv_values(root / ".env.local")
url = make_url(values["DATABASE_URL_UNPOOLED"]).set(drivername="postgresql+psycopg")
admin = create_engine(url, pool_pre_ping=True)
schema = "tradeai_verify_" + uuid.uuid4().hex
process = None
with admin.begin() as connection:
    connection.execute(text(f'CREATE SCHEMA "{schema}"'))
try:
    isolated = url.update_query_dict({"options": f"-csearch_path={schema}"})
    env = dict(os.environ, DATABASE_URL=isolated.render_as_string(hide_password=False),
        PYTHON_DOTENV_DISABLED="1", EMAIL_SYNC_INTERVAL_MINUTES="0",
        TOKEN_ENCRYPTION_KEY="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        SESSION_SECRET="synthetic-test-session-secret-0000000000000000",
        COMPANY_EMAIL_ADDRESSES="sales@example.test", ANTHROPIC_API_KEY="synthetic-not-used",
        ANTHROPIC_MODEL="synthetic-test-model", ONLINE="false")
    setup = "from app.main import app; from app.core.passwords import hash_password; from app.repositories.user_repository import save_user; save_user('verification@example.test',hash_password('synthetic-password-only'))"
    result = subprocess.run([sys.executable, "-c", setup], cwd=root / "backend", env=env, capture_output=True)
    if result.returncode:
        raise RuntimeError("Isolated schema/application initialization failed; no credentials printed")
    print("PASS: SQLAlchemy schema and synthetic login created on Neon")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as logs:
        for phase in ("write", "restart"):
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=root / "backend", env=env, stdout=logs, stderr=logs)
            with httpx.Client(base_url=base, timeout=30) as client:
                for attempt in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Verification server exited before becoming ready")
                    try:
                        if client.get("/health").status_code == 200: break
                    except httpx.ConnectError: pass
                    time.sleep(.2)
                else: raise RuntimeError("Verification server did not start")
                assert client.post("/api/login", json={"email":"verification@example.test", "password":"synthetic-password-only"}).status_code == 200
                assert client.get("/inbox").status_code == 200
                if phase == "write":
                    book=Workbook(); sheet=book.active
                    sheet.append(["Product", "Unit price"]); sheet.append(["Synthetic Neon persistence product", 1.25])
                    data=io.BytesIO(); book.save(data)
                    response=client.put("/api/prices",content=data.getvalue(),headers={"Content-Type":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})
                    assert response.status_code == 200 and response.json()["loaded"] == 1
                    print("PASS: running app login, Inbox route and Excel upload saved to Neon")
                prices=client.get("/api/prices").json()
                assert len(prices)==1 and prices[0]["name"]=="Synthetic Neon persistence product" and prices[0]["prices"]["unit"]=="1.25"
                if phase == "restart": print("PASS: login and saved price survived a full application process restart")
            process.terminate(); process.wait(timeout=15); process=None
finally:
    if process is not None:
        process.terminate(); process.wait(timeout=15)
    with admin.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    admin.dispose()
    print("PASS: disposable verification schema removed; existing data untouched")
