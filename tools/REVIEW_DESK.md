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

Focus now renders every other queued email in the lower scrollable stack, with a visible count and Scroll to browse hint. Mouse wheel, touch scrolling, and keyboard arrows/Home/End browse the queue; clicking or pressing Enter opens that email synchronously in its saved color. The queue retains its scroll position during selection. Run `python tools/verify_focus_queue.py` for a 19-email synthetic test including distant selection, color preservation, reload, keyboard controls, and mobile sizing. The sample preview also now contains 19 invented requests so the full interaction can be reviewed manually.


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
