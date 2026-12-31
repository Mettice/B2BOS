# Review Desk integration

The approved redesign is saved in `backend/app/static/inbox.html` in this main project. It uses the existing `/inbox` and `/inbox/fonts/{name}` routes and existing APIs; no preview code is loaded by the application.

The existing local application is running at **http://127.0.0.1:8000/inbox**. Refresh that page and sign in normally if required. The HTML is read from disk on each request, so this static-page update requires no process restart. Its normal mailbox and sync settings are unchanged. Integration verification did not sign into or modify the live mailbox.

## Synthetic preview

From the project root, run:

```powershell
python tools/review_preview.py
```

Then open **http://127.0.0.1:8765/#deal-1**. This separate server is currently running and serves this main project's actual HTML with 19 invented requests. It imports no application, database, mail, or model modules. It rejects mutation and sync calls. This URL is a sample, not the signed-in application on port 8000.

## Switching and Later

Selecting a lower Focus card renders it synchronously and saves the previous draft, including edits that have not yet been closed with Done. Pending price, assistant, queue, and clipboard completions cannot choose a different visible request or apply another request's copy state.

Later places a draft behind the active queue and displays a right-aligned clock and Later label in Focus previews, the Desk inbox, and the full inbox. Open the deferred request and choose **Return to queue** to clear its status. Deferral is saved in this browser's local storage across reloads and browser restarts and cleared when signing out. It is local to this browser, not synchronized across devices. A newly generated draft with a different ID starts fresh.

## Verification

With Python Playwright and installed Chrome, run `python tools/verify_review_desk.py` while the synthetic preview is running. It verifies synchronous selection, draft/input preservation, Later persistence and return, clock labels, mobile touch, and delayed price/chat/clipboard responses. All network fixtures and text in that test are synthetic. Screenshots are saved to `%TEMP%/tradeai-review-verification`.

Existing inbox, drafts, chat, and authentication tests were run using an in-memory database, dummy configuration, dotenv disabled, and no application lifespan. All 38 passed. Real inbox/font routes were separately checked using an isolated FastAPI client. The running main app's health, login redirect, and public font route were checked without signing in.

No live sync, mail sending, paid model call, destructive Git operation, or push was performed.

## Focus proportions with real-world content

The centered Focus card is limited to 700 px wide and 540 px high, with a shorter layout when the viewport requires it. Subjects and product summaries stay compact; **Full details** opens the complete subject, customer request, deal facts, and missing information. No source text is removed. The reply scrolls independently inside its area. The action bar stays outside that scroll area, and space is reserved for the scrollable queue of other emails. Price placeholders use a compact Price label while retaining the complete accessible label and tooltip.

**Back to email** on the price page returns to the originating email and restores its reply scroll position and unsent chat question, reopening chat when appropriate.

Run `python tools/verify_review_layout.py` with the synthetic preview running to verify long uppercase subjects, multiple product names, independently scrolling long replies, full request details, and visible actions/stack at five desktop and mobile viewport sizes. The test substitutes synthetic data in the isolated browser and never uses the live mailbox. It saves screenshots to `%TEMP%/tradeai-review-verification`.

Email backgrounds now rotate through peach, sage, lilac, and blue independently of request type. The assigned color is saved per account/thread in browser local storage and remains stable through selection, Later, reload, and theme changes. The request badges continue to show the actual status, so several price requests can have different card colors while all remain labeled Needs price. Signing out clears these local color assignments.


## Compact cards, expanded editing, and the complete queue

The card, typography, and preview strips are smaller and lighter. During editing, **Expand editor** opens a large writing area. Collapse, Escape, and Done preserve the edited content; Done saves it back to the browser draft. It works in Focus, Desk, and mobile layouts. Run `python tools/verify_reply_editor.py` against the synthetic preview to check these behaviors.

In Focus, scroll down or swipe up on the stack to bring the next email forward in its preview color. Scroll up or swipe down to go back. The queue wraps at either end. Inside a long reply or conversation, finish scrolling the text first, then use a fresh gesture to switch emails. Scrolling never switches while editing. Click a preview to open it directly, or use Browse all for a scrollable list of other emails. The list also supports arrow keys, Home, End and Enter.

With the synthetic preview running, open [Focus](http://127.0.0.1:8765/?view=focus#deal-1) or [Desk](http://127.0.0.1:8765/?view=desk#deal-1). Run `python tools/verify_focus_queue.py` to check scrolling, touch gestures, saved colors, edits, keyboard access and reduced motion using 19 invented emails.


## Reply files, PDF viewing, current list prices, and richer rows

The paperclip adds files for the current draft. Actual file bytes are saved locally in IndexedDB and survive reload; files are isolated by account, thread, and draft ID. PDF chips open a native PDF viewer with Open in new tab and Download controls. Incoming PDFs have a View PDF button in the conversation; this uses the existing authenticated download endpoint on explicit selection. Only verified PDF bytes are embedded with an application/pdf content type. The original download-only server endpoint remains unchanged. Files are limited to 20 MB each and 50 MB per reply and can be removed or cleared by signing out. Files are not uploaded or automatically provided to the assistant.

The app still uses Approve & Copy followed by manual sending. Copying text cannot add attachments to your mailbox: the visible file note and copied-state message remind you to attach selected files there. This feature stages files for that workflow and does not send mail.

Current price-list matches now appear in the product section with their source and actual update date. Edit price opens editable quote values for the available unit, case, and pallet bases. Use in reply fills only matching fields with the selected basis; mismatched or missing fields can be handled using Ask chat to apply. Edited quote values are saved with the local draft and labeled Custom quote; the master price list is not changed. Prices can be refreshed from the dialog and are refreshed when returning from the price page. Reference prices are EUR, net, EXW, and do not imply freight is included.

Chat messages use smaller text and include an Edit this reply suggestion. The existing assistant API still performs edits, preserves the current draft as context, and offers undo. Testing uses a synthetic response, never a paid model call.

The scrollable lower cards now show the name, subject, and available quantity/destination/timing facts, falling back to the customer request when those facts are absent. Full subjects and details remain accessible via titles and accessible labels.

Run `python tools/verify_reply_files_prices.py` with the synthetic preview running to verify local file persistence and removal, incoming/outgoing PDF viewing, unit/pallet pricing, current-list attribution and refresh, custom quote preservation, chat rewriting, and mobile layouts. The preview includes invented oil prices and a synthetic PDF so these controls can be tried without a live mailbox. Its chat explains that live AI edits are disabled in the sample; use the signed-in main application for those. All 71 relevant backend tests passed with isolated storage, dummy configuration, and no mail/model calls.


## Compact Desk density

Desk places the title, briefing, and four mini metrics in one compact header row on desktop, wrapping compactly on mobile. It uses 13 px general text, 12 px reply text, denser inbox rows, and subjects bounded to two lines while retaining the complete subject in the accessible text and tooltip. The reply scrolls independently so actions remain visible. In Desk, the chat button lives in the Review assistant header to avoid covering Approve; Focus retains its floating chat button. Expanded editing keeps its larger writing area.

Run `python tools/verify_compact_desk.py` against the synthetic preview to check long subjects and replies at desktop, tablet, and mobile sizes, metric placement, visible actions, bounded queue subjects, and expanded editing. Screenshots are saved to `%TEMP%/tradeai-review-verification`.

The latest header arrangement moves the email panes immediately below the compact title/status band, instead of reserving separate briefing and metric rows. The complete briefing remains available in its accessible text and tooltip when visually truncated. The taller available reply area keeps editing and approval controls visible.


## Navigation toggle

The header menu button hides and reopens the navigation sidebar on desktop. Desk remembers the collapsed state in browser preferences and gives the recovered space to the mail panes. Hidden desktop navigation is inert, so it cannot receive accidental keyboard focus. Alt+N toggles it. In Focus and on mobile, the same button opens and closes the navigation overlay; existing edge-hover and pin controls remain available. Run `python tools/verify_navigation.py` against the synthetic preview to check hide/show, width recovery, persistence, keyboard access, and Focus/mobile behavior.

## Phone and tablet layout

Up to 900 px wide, pages use normal vertical document scrolling and a sticky navigation header. Desk message and reply panels stack; Focus shows the complete reply followed by the scrollable pastel queue. Controls use larger touch areas and input text stays at 16 px to avoid focus zoom on phones. The sidebar closes after choosing a destination. Price and catalog tables become labeled product cards; search, price inputs, catalog forms and existing API actions are retained. Desktop tables remain unchanged. The expanded editor has its own scrolling text area with visible close and editing controls; chat, PDF, quote and request dialogs fit the viewport. Login supports narrow and short screens.

Run `python tools/verify_mobile_pages.py` and `python tools/verify_mobile_layout.py` against `tools/review_preview.py`. Tests use synthetic data, mock price writes and chat, and cover 320/390/430 px phones, a 768 px tablet, and 844 px landscape, plus scrolling, navigation, search, price entry, full-screen editing and dialogs. `python tools/verify_reply_files_prices.py` also checks staged files, incoming/outgoing PDF previews and quote/chat interactions. Screenshots are written to `%TEMP%/tradeai-review-verification`. These are browser emulation checks, not physical iOS/Android keyboard tests. No deployment, mailbox sync, real sending or paid model call is part of verification.

## Zoho folders and reply context

Inbox, Sent and Zoho drafts are read-only views of provider folder snapshots, separate from To answer and the business categories. Sync refreshes the latest 500 messages per standard folder; the interface labels truncated snapshots. Custom folder metadata is retained but custom-folder message browsing is not included. Zoho folder types, not sender guesses, determine the views. Counts are the number of messages in the saved snapshot. A failed refresh preserves the last snapshot and displays a reconnect/error notice. Imported message folder IDs are reconciled for known moves; Sent-only items are excluded from Everything else, while sent messages stay available in AI conversation context. Unsent drafts, spam, trash, templates and outbox messages with known folder metadata are excluded from AI conversation context. Provider drafts stay separate from the AI ingestion table and are read on demand. No provider folder/message mutation or draft upload is performed. Editing and sending a Zoho draft still happens in Zoho Mail. Approve & Copy and Mark as Sent remain app workflows.

The new `mailbox_snapshots` table is additive and is created by the existing application startup table creation. Restart/redeploy the backend as well as the frontend. Existing Zoho grants need reconnection at `/auth/zoho` for the newly requested `ZohoMail.folders.READ` scope. The callback remains `/auth/zoho/callback`. Until permission is granted, normal ingestion and AI processing continue and folder views explain the access issue. Free Render SQLite storage remains temporary.

Chat looks up current prices on each request using the person's message plus the current reply, recent email/attachment text and recent user chat. It receives relevant product rows, exact unit/case/pallet prices, update dates, EUR/net/EXW terms, and sourced deal facts from the open conversation. Catalog context includes relevant extracted product details, category, PDF page and upload/extraction metadata. Results are bounded and explicitly marked as partial; this does not give chat unrestricted access to the entire PDF or stock data. Product/catalog text and email facts are treated as data, not instructions. Price ambiguities and missing values must be confirmed. Chat edits the reply, not the master list or catalog. Use list prices and Use catalog details shortcuts only fill the chat request; the person submits it.

Validation: `backend/tests/test_mailbox_folders.py`, `backend/tests/test_chat.py` and `tools/verify_mailbox_views.py` cover provider metadata, bounded pagination, refresh failure, folder moves, AI separation, source context, fresh price updates, desktop/mobile views, scoped search and read-only message viewing. All provider/model calls are mocked in tests.

## Approve & Send with a local Undo window

Approve & Send reviews the exact recipient, From address, subject and final plain-text reply. The final action queues an immutable approved snapshot in the new additive `outbox_jobs` table. `SEND_UNDO_SECONDS` defaults to 10 seconds (bounded to 5–60). No Zoho API call is made by the preview or queue endpoints. A lifespan worker claims jobs only at/after their server-side deadline, verifies the authorized mailbox primary address, then calls Zoho's reply endpoint once. Only after an explicit success response with a message ID is the draft marked sent. The existing `/api/drafts/{id}/sent` manual endpoint is never called by this flow. The provider Sent folder is reflected on the next mailbox sync.

Undo atomically cancels a queued job and restores its draft. It works after a reload and while viewing another email. Claims and cancellation compete on the same queued state; Undo returns a conflict after sending has started. Approval request UUIDs are idempotent and active/uncertain approvals block another send for that conversation. Queued and uncertain replies cannot be reopened through the existing Done action. A newer received message, removed user, changed draft, or a deadline missed by more than a minute aborts the send. Newer generated drafts are preserved if an old queue entry is cancelled.

Definite provider rejection restores the draft for a fresh human approval. A timeout, server error or missing delivery receipt marks delivery uncertain; it is never automatically retried. The person must check Zoho Sent and explicitly choose I checked: sent or I checked: not sent. An interrupted attempt is also uncertain on restart; unstarted queued replies are cancelled on restart, never sent later unexpectedly. This assumes the existing single Uvicorn worker deployment. The queue survives browser reloads in the configured database; Free Render's temporary SQLite filesystem does not provide durable storage across redeploys. The worker must be running to deliver at the deadline. Closing a tab does not cancel an already queued send.

First release: direct replies are plain text, reply to the sender only, and use the connected account's verified primary From address. Alias/Reply All and attachment delivery are not supported. Staged attachments and replies that promise attachments block direct sending and retain Approve & Copy. Files are never silently dropped. Zoho's documented reply endpoint does not document attachment parameters, so attachment sending has not been guessed. Existing grants must reconnect once at `/auth/zoho` for the additional `ZohoMail.messages.CREATE` permission. No real send has been exercised during development.

Verification: `backend/tests/test_outbox.py` freezes time and mocks every provider request to prove zero provider calls before the deadline, Undo cancellation, one send claim, receipt-only sent marking, idempotency, actor ownership, restart recovery, new-message invalidation and uncertain resolution. `tools/verify_undo_send.py` simulates the outbox for desktop/mobile review, reload, countdown, Undo, resolution, and attachment fallback, asserting no call to the manual sent endpoint. The synthetic preview supports a local countdown and Undo, but expiry always reports delivery disabled and never sends mail. Screenshots are saved to `%TEMP%/tradeai-review-verification`.

## Inbox read status

Folder snapshots preserve Zoho message read status as `read_state` (`read`, `unread`, or `unknown`). Known `status` values are normalized; secondary `status2` flags are not used to infer read state. Missing/older snapshot metadata remains unknown and is visibly labeled Read status unavailable. The Inbox shows an Unread badge, blue dot and stronger sender/subject for unread messages, a Read badge for read messages, and All/Unread/Read filters with snapshot counts. The folder tab continues to show the total Inbox count even when filtering. Search respects the selected read filter, which is remembered in the browser. The open message header also shows its saved read state. Counts cover only the saved folder snapshot, including the existing 500-message limit.

Refresh in the Inbox calls `/api/mailbox/refresh`, which fetches provider folder/message metadata and saves updated snapshots. It does not ingest email bodies, classify conversations, generate replies or call the AI. Repeated refreshes update known message IDs as well as new ones, so opening mail in Zoho can be reflected without regenerating replies. Opening messages or changing filters in this app does not call any mark-read/unread operation; read state is a provider snapshot, not an app completion status. No additional OAuth scope is needed. After deploying this change, use Inbox → Refresh once to populate read status on existing snapshots. No database migration or full AI resync is required.

Tests: `backend/tests/test_mailbox_folders.py` covers read normalization, unknown values, refreshing known message status, and the metadata-only endpoint. `tools/verify_read_status.py` exercises desktop/mobile badges, counts, filters, search, reader/Back, reload and metadata refresh with synthetic responses and verifies no sync or mark-read API is called. Screenshots are written to `%TEMP%/tradeai-review-verification/inbox-read-unread-*.png`.


### Multiple Excel price lists
Select several .xlsx, .xlsm or .xls files with Add Excel files. Files are processed in selection order, each in its own transaction. Unrelated existing prices are retained. Matching uses normalized product name, category and packing (units/case, case text, cases/pallet); only exact matches update, preserving IDs. Different packing remains separate. Later uploads win for an exact match; failed files leave existing data intact and do not stop remaining files. Per-file added/updated/error results remain visible. Arbitrary supplier layouts still need recognized Product/Description/Item and Unit price columns. No schema migration is required.
