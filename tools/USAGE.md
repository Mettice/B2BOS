# Workspace usage

Open **Usage** in the Review Desk sidebar or visit `/usage` while signed in. In the original workspace, access requires the email set in `USAGE_ADMIN_EMAIL`, falling back to `WORKSPACE_ADMIN_EMAIL` and then `INITIAL_ADMIN_EMAIL`. Owners of additional companies can see their own workspace totals.

Email, AI and storage totals cover the active company. Project-wide Neon counters appear only in the original workspace for the usage administrator. The shared Neon budget can pause scheduled sync across all companies. See [company workspaces](WORKSPACES.md) for deployment boundaries.

## Enable on Render

1. Keep the existing pooled `DATABASE_URL`, session and encryption secrets. Deploy the changed backend and static files together. Startup creates the new `ai_usage` table when PostgreSQL is reachable. No historical AI runs are replayed.
2. In [Neon organization settings](https://neon.com/docs/manage/api-keys), create a **project-scoped** key for the project that backs this deployment. The key has editor privileges inside its project. Store it as a secret only on the server. Avoid putting it in screenshots, Git, the browser or a client bundle.
3. Add the following server variables. The example uses this deployment's Neon project. Replace the placeholder with the key. If the owner account differs from the bootstrap email, set `USAGE_ADMIN_EMAIL` to that account.

```dotenv
NEON_PROJECT_ID=flat-rice-20345736
NEON_USAGE_API_KEY=<project-scoped key>
USAGE_PAUSE_AUTO_SYNC_PERCENT=90
```

4. Verify the owner sees a current check time, reset date and **Guard on** or **Paused**. If the panel reports missing configuration or no reading, investigate it before relying on the pause. The database connection string alone cannot supply project usage. Test a separate ordinary account for denied access.
5. The default budgets are 5 decimal GB and 100 CU-hours, based on [Neon's Free plan](https://neon.com/docs/introduction/plans). Change `NEON_TRANSFER_LIMIT_GB` and `NEON_COMPUTE_LIMIT_HOURS` to positive numbers if your plan or desired budgets differ. Readings are project-wide. The [Neon project API](https://neon.com/docs/introduction/usage-calculations) combines public and private transfer. The app database size includes indexes and can differ from provider storage accounting.

## What happens at a threshold

- The server checks before each scheduled sync, when the owner opens Usage and during active owner inbox refreshes. Each process caches a result for five minutes. Warnings appear in the sidebar and server logs at 50%, 75%, 90% and 100%. There are no outbound email or SMS alerts.
- Setting `USAGE_PAUSE_AUTO_SYNC_PERCENT` between 1 and 100 skips new scheduled syncs when either budget reaches the threshold. Omit it for warnings only. When the readings fall below the threshold, the next scheduled check permits syncing again. Setting `EMAIL_SYNC_INTERVAL_MINUTES=0` disables the scheduler entirely.
- During a temporary API failure the last known reading remains in effect in the same process until its billing period ends. With no valid reading, protection is inactive. API data can lag. Already running jobs, manual sync, inbox reads, other deployments and sending can still consume resources. This cannot guarantee that a quota is never exhausted.
- If the database is suspended the app cannot start or authenticate. Use the Neon console to check the current allowance and reset time. Changing the app does not restore suspended service.

## Measurement

Mailbox counts use UTC creation and classification dates of records still in the database. A sync checks small per-account fields before retrieving full message bodies or attachment text. New messages, missing facts, unchecked files and refreshed attachments remain eligible for processing. Folder discovery and scans of message metadata still occur.

AI counts cover responses with token metadata received after deployment. The app records task, time, model, token counts and estimated USD cost without copying customer content into the usage table. Failed requests, provider retries, missing usage, failures to record usage and earlier work can make these estimates incomplete. Unknown prices display a dash. Direct API estimates use the standard [Haiku 4.5](https://platform.claude.com/docs/en/models/haiku-4-5/overview) and [Sonnet 5.6](https://platform.claude.com/docs/en/models/sonnet-5-6/overview) rates in `backend/app/services/usage_service.py`. Check the provider invoice before billing a client.

## Local verification

From the repository root, `python tools/review_preview.py --port 8765` serves an isolated sample at [localhost](http://127.0.0.1:8765/usage). The preview never imports the application or connects to a mailbox, AI or database. Run `python tools/verify_usage.py` with Playwright and Chrome for browser checks. Run `npm run build` for Python and inline JavaScript checks. From the backend directory, run the tests using a disposable local database and synthetic credentials only.
