# Persistent database setup

The project is linked to Neon project `flat-rice-20345736`, branch `production`, organization `org-snowy-forest-47724102`. Only Postgres is used; existing app login, Zoho and model providers are preserved.

Private connection strings live in root `.env.local`; `.neon`, `.env*` and `node_modules/` remain git-ignored. Never commit or share the connection strings. Backend .env and process environment take precedence. CLI pulls do not automatically update Render environment variables.

## Render handoff

1. Commit and push the app changes, including `backend/requirements.txt`, database/config modules and Neon/build files. Do not commit .env files.
2. Before redeploying, export the currently running Render SQLite database if you want to retain its data. A new Neon database does not automatically import SQLite rows. Existing local and Render SQLite databases are untouched by this setup. No mailbox connection or generated replies have been migrated.
3. Set Render `DATABASE_URL` to the exact pooled value from root `.env.local`. Preserve its SSL and channel binding query parameters. Keep the existing `TOKEN_ENCRYPTION_KEY`, `SESSION_SECRET` and other app secrets unchanged. The Python SQLAlchemy adapter selects psycopg automatically.
4. Keep root directory `backend` and existing Python start command. The first-user bootstrap still works against Neon. Retain `EMAIL_SYNC_INTERVAL_MINUTES=0` until existing data migration or deliberate one-time connection/sync is decided.
5. Deploy. Production tables have already been initialized additively. Existing rows were preserved; no users or mailbox data were inserted by setup. Future deployments that use the same DATABASE_URL retain database records.

Uploaded files stored on Render's filesystem and browser-staged attachments do not become durable just by moving the database. Catalog PDF/attachment file paths must be separately reviewed before claiming full file persistence.

## Verification

`npm run build` compiles Python app modules and validates inline browser JavaScript without starting services. This remains a Python/FastAPI app, not a Node web server.

Run `python tools/verify_neon.py` with the backend virtualenv. It creates a unique disposable schema, starts the actual app, logs in with an invented user, uploads an invented price workbook, restarts the server, and verifies the user and price persist. It deletes only that unique schema on completion. Automatic mail sync is disabled and the isolated schema contains no mailbox credentials or send jobs. No paid model calls or mail sends occur.

`python tools/init_database.py` creates missing ORM tables using the direct URL. It never imports main or starts workers. It is not a migration tool for existing column changes or a SQLite data importer.
