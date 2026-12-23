"""Print the drafts waiting for approval.

Run from backend/:  python -m tests.show_drafts
"""
import app.core.config  # noqa: F401
from app.db.database import SessionLocal
from app.db.models import ReplyDraftRecord


with SessionLocal() as db:
    drafts = db.query(ReplyDraftRecord).filter_by(status="waiting").all()

print("Waiting:", len(drafts))

for number, draft in enumerate(drafts, start=1):
    print(f"\n{'=' * 60}\nDRAFT {number}")
    print("They want:", draft.customer_wants)

    for title, lines in (
        ("Missing", draft.missing_information),
        ("Check", draft.points_to_check),
        ("WARNING", draft.warnings)
    ):
        for line in lines:
            print(f"{title}: {line}")

    print(f"\n{draft.draft}")
