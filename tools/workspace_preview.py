"""Temporary loopback demo with synthetic companies. Never runs provider jobs."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import sys
import tempfile


def deny_external(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] not in ("127.0.0.1", "::1"):
        raise RuntimeError("External services disabled in the workspace demo")


def build(folder, *, signup_demo=False):
    sys.addaudithook(deny_external)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    owner = "owner@example.test"
    os.environ.update(
        DATABASE_URL="sqlite:///" + (Path(folder) / "preview.db").as_posix(),
        APP_NAME="TradeAI · Demo", COMPANY_NAME="Harbor Foods",
        COMPANY_EMAIL_ADDRESSES="sales@harbor.example.test", WORKSPACE_ADMIN_EMAIL=owner,
        USAGE_ADMIN_EMAIL=owner, INITIAL_ADMIN_EMAIL=owner, SESSION_SECRET=secrets.token_urlsafe(40),
        ANTHROPIC_API_KEY="demo", NEON_USAGE_API_KEY="", NEON_PROJECT_ID="",
        ZOHO_CLIENT_ID="demo", ZOHO_CLIENT_SECRET="demo", ZOHO_ACCOUNTS_URL="https://example.test",
        ZOHO_API_BASE_URL="https://example.test", ZOHO_REDIRECT_URI="https://example.test",
        TOKEN_ENCRYPTION_KEY="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        EMAIL_SYNC_INTERVAL_MINUTES="0", ONLINE="false",
        PUBLIC_SIGNUP_ENABLED="true" if signup_demo else "false",
        PUBLIC_SIGNUP_MAX_WORKSPACES="",
    )
    from fastapi.responses import JSONResponse
    from app.main import app
    from app.db.database import SessionLocal
    from app.db.models import Email, PriceRecord, ReplyDraftRecord, ConversationStateRecord
    from app.core.passwords import hash_password
    from app.core.workspace import use_workspace, primary
    from app.repositories import user_repository as users, workspace_repository as directory

    @app.middleware("http")
    async def disable_external(request, call_next):
        path = request.url.path
        if signup_demo and path == "/auth/zoho/callback":
            return await call_next(request)
        if (path.startswith(("/auth/", "/sync/", "/api/outbox/"))
                or path.endswith(("/chat", "/queue-send", "/refresh"))
                or (path == "/api/catalog" and request.method == "PUT")):
            return JSONResponse({"detail":"Disabled in this local demo."},status_code=403)
        return await call_next(request)

    users.save_user(owner,hash_password("WorkspaceDemo!"))
    users.save_user("mila@example.test",hash_password(secrets.token_urlsafe(30)))
    directory.initialize()
    second = directory.create_workspace(users.get_user_by_email(owner).id, "Alpine Trading",
                                        ["orders@alpine.example.test"])
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    for company, product, contact in [(primary(),"Olive oil","Luca Moretti"), (second,"Mineral water","Alice Martin")]:
        with use_workspace(company), SessionLocal() as db:
            db.add(PriceRecord(name=product,category="Products",case_text="12",unit_price=2.75,updated_at=stamp))
            db.add(Email(account_id="demo",message_id="1",thread_id="one",folder_id="inbox",
                         sender=contact+" <buyer@example.test>",recipient=company.addresses[0],
                         subject=product+" · June delivery",received_at=stamp,
                         message_text=f"Please quote two pallets of {product.lower()}.",
                         body="Fictional request"))
            db.add(ConversationStateRecord(account_id="demo", thread_id="one", last_message_id="1",
                                           state={},model_used="sample"))
            db.add(ReplyDraftRecord(account_id="demo",thread_id="one",answers_message_id="1",
                      contact_type="buyer",urgency="normal",urgency_reason="",
                      customer_wants=f"Two pallets of {product.lower()}.",
                      missing_information=[],points_to_check=[],warnings=[],model_used="demo",
                      draft=f"Hello {contact.split()[0]},\n\nThank you for asking about {product.lower()}. Could you confirm the delivery address?\n\nBest regards,\nAlex"))
            db.commit()
    return app


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="workspace-preview-") as directory:
        demo = build(directory)
        print(f"Fictional data only · http://127.0.0.1:{args.port}/login", flush=True)
        try:
            uvicorn.run(demo, host="127.0.0.1", port=args.port, lifespan="off", log_level="error")
        finally:
            from app.db.database import engine, company_engine
            from app.repositories.workspace_repository import initialize
            for space in initialize():
                company_engine(engine, space.id).dispose()
