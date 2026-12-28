# First login on Render Free

Free Render web services do not provide Shell access. The existing app can create its first user from private environment variables in the start command; no public registration endpoint or code push is required for this method, provided the deployed version has `app.repositories.user_repository` and the existing login feature.

1. On your computer, open PowerShell in `C:\Users\efuet\tradeai` and run:

   ```powershell
   .\venv\Scripts\python.exe tools\render_login_setup.py
   ```

2. Enter your app email and choose and confirm a password. Password input is hidden. The tool runs locally, makes no network requests, and does not change your local database. It outputs an email value, a password hash, and a start command. Keep the output private; do not put it in GitHub or chat.

3. In the Render service's **Environment** page, add the generated values as private environment variables:

   - `INITIAL_ADMIN_EMAIL`
   - `INITIAL_ADMIN_PASSWORD_HASH`

   Copy only the value after `=` into each value field. Preserve the hash exactly, including its `$` separator. Use the app email and password you chose, not your Render or Zoho credentials.

4. In **Settings → Build & Deploy**, keep **Root Directory** as `backend`. Replace **Start Command** with the exact command printed by the tool. Keep your existing required app settings, including `SESSION_SECRET`, `TOKEN_ENCRYPTION_KEY`, and `COMPANY_EMAIL_ADDRESSES`. Set `ONLINE=true` for secure HTTPS cookies on the hosted app.

5. Save and redeploy. After it is live, open the public service URL followed by `/login` and sign in with the email and original password you chose locally.

The command uses the existing password-hashing and user repository code. It only creates an account if the user table is empty. It does not reset existing users or increment their session versions on restart. There is no default password or unauthenticated account-creation API. Mail and AI startup settings are unchanged by this helper; set `EMAIL_SYNC_INTERVAL_MINUTES=0` separately if you want automatic syncing disabled while setting up the deployment.

If the hosted database already contains users, this setup deliberately leaves them unchanged. Use the existing credentials or arrange a separate authenticated recovery process.

**Storage:** SQLite in a Free Render service's local filesystem is temporary. Keep the two environment variables while relying on this setup: an empty database can recreate this login on startup. They cannot restore emails, prices, catalogs, other accounts, or connected-mailbox tokens. Configure durable external database storage before relying on the service for real business data. A persistent database also lets you remove the bootstrap command after initial setup.
