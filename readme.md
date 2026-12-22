# B2BOS

Turns messy B2B trade emails into structured deals and verified quotes, with a human approving every reply.

> **Work in progress.** Today it connects to a mailbox, stores emails and classifies them. Deal extraction, quoting and replies are not built yet. See [Status](#status).

## The problem

In B2B trading, writing the reply is the easy part. The slow part comes before it: finding the latest price in a long thread, remembering what was agreed, checking certificates, and spotting what is missing.

Email threads make this harder for an LLM too. Every reply carries the old conversation with it, so an outdated price sits right next to the current one.

## How it works today

```mermaid
flowchart LR
    A[Zoho Mail] -->|OAuth, read-only| B[Ingestion]
    B --> C[HTML cleaning]
    C --> D[(SQLite)]
    D --> E[Claude classification]
    E --> D
```

Each email gets a category (quotation request, price negotiation, complaint and so on), an intent, a priority, a short summary and a "needs a reply" flag.

## Status

| Feature | State |
|---|---|
| Zoho OAuth with encrypted tokens and automatic refresh | Working |
| Email ingestion with duplicate protection | Working |
| Email classification with Claude, validated by Pydantic | Working |
| Removing quoted history from replies | Built and tested, not in the pipeline yet |
| Thread and date tracking | Next |
| Deal record: product, quantity, price, terms, source email | Planned |
| Deal checks: changed bank details, mismatched domains, missing terms | Planned |
| Draft replies with human approval | Planned |
| Document search for product specs and certificates | Planned |

### What the parser handles

On one real six-email thread, the first version cut the text from 24,244 to 5,563 characters (77%). That is a single thread, not a benchmark.

The first version also deleted answers typed inside quoted text, dropped forwarded requests and glued table columns together. Those cases are now fixed and covered by tests, using invented data.

When the parser is unsure, it keeps the text. A longer prompt costs a little; a deleted price costs a deal.

### Known limits

- Reply headers are recognised in English, French and German only.
- An Outlook forward looks the same as a reply, so it is recognised by its subject (FW, TR, WG).
- Answers typed inside an Outlook quote are only caught if the sender mentions them, as in "see my answers below".

## Design decisions

- **Code where the rules are clear, AI where they are not.** Cleaning, duplicate checks and validation are plain Python. Claude handles meaning.
- **Emails are untrusted input.** The classifier is told never to follow instructions found inside an email.
- **Prices will come from a database, never from the model.** Claude will write the sentence around a number, not choose the number.
- **Nothing gets sent without a human.** Mailbox access is read-only.

## Project structure

```
backend/
  app/
    main.py              FastAPI app and OAuth callback
    core/                settings, token encryption
    db/                  database connection and tables
    schemas/             Pydantic models
    repositories/        saving and reading records
    integrations/zoho/   OAuth URL, token refresh, mail API
    services/            parsing, ingestion, classification
  tests/                 parser tests and manual check scripts
```

## Run it locally

You need Python 3.10 or newer, a Zoho API client and an Anthropic API key.

**1. Install**

```bash
git clone https://github.com/Mettice/B2BOS.git
cd B2BOS
python -m venv venv
venv\Scripts\activate        # macOS/Linux: source venv/bin/activate
cd backend
pip install -r requirements.txt
```

**2. Create `backend/.env`**

```
ZOHO_CLIENT_ID=
ZOHO_CLIENT_SECRET=
ZOHO_REDIRECT_URI=http://localhost:8000/auth/zoho/callback
ZOHO_ACCOUNTS_URL=https://accounts.zoho.com
ZOHO_API_BASE_URL=https://mail.zoho.com
SESSION_SECRET=
TOKEN_ENCRYPTION_KEY=
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=

# Only used by the scripts in tests/
ZOHO_TEST_ACCOUNT_ID=
ZOHO_TEST_THREAD_ID=
```

Use the Zoho domain for your region, such as `.eu`. The redirect URI must match the one in your Zoho API client.

Generate the encryption key with:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

**3. Start the app and connect your mailbox**

```bash
uvicorn app.main:app --reload
```

Open `http://localhost:8000/auth/zoho` and sign in. The response shows your `account_id`.

**4. Import and classify emails**

Put that `account_id` in `.env` as `ZOHO_TEST_ACCOUNT_ID`, then run from `backend`:

```bash
python -m tests.test_email_ingestion
python -m tests.test_classification_pipeline
```

The first command imports your 5 latest emails. The second sends up to 5 unclassified ones to Claude, which uses API credits.

`ZOHO_TEST_THREAD_ID` is only needed for `python -m tests.test_email_thread`. You can find thread IDs in the output of `python -m tests.test_email_service`.

**5. Run the parser tests**

```bash
python -m pytest tests/test_email_parser.py
```

These need no mailbox or API key. The other files in `tests/` are scripts that use your live accounts.

## Built with

Python, FastAPI, SQLAlchemy, SQLite, Pydantic, BeautifulSoup, Claude, Zoho Mail API

## Author

Built step by step by [Dion](https://github.com/Mettice).
