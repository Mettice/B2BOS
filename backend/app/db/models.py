from datetime import datetime, timezone

from app.db.database import Base

from sqlalchemy import Boolean, ForeignKey, JSON, Float




from sqlalchemy import (
    Column,
    Integer,
    LargeBinary,
    String,
    Text,
    DateTime,
    UniqueConstraint
)
from sqlalchemy.orm import Mapped, mapped_column


class AIUsageRecord(Base):
    """Metering metadata only. Never store prompts, recipients or generated content."""
    __tablename__ = "ai_usage"

    id = Column(Integer, primary_key=True)
    recorded_at = Column(DateTime, nullable=False, index=True)
    operation = Column(String(40), nullable=False)
    model = Column(String(100), nullable=False)
    input_tokens = Column(Integer, nullable=False)
    output_tokens = Column(Integer, nullable=False)
    cache_reads = Column(Integer, nullable=False)
    cache_writes = Column(Integer, nullable=False)
    estimated_usd = Column(Float, nullable=True)


class ZohoToken(Base):
    __tablename__ = "zoho_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    access_token: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)



class MailboxSnapshot(Base):
    __tablename__ = "mailbox_snapshots"
    account_id = Column(String, primary_key=True)
    folders = Column(JSON, nullable=False, default=list)
    problem = Column(Text, nullable=True)
    refreshed_at = Column(DateTime, nullable=True)


class Email(Base):
    __tablename__ = "emails"

    id = Column(Integer, primary_key=True, index=True)

    account_id = Column(String, nullable=False)
    message_id = Column(String, nullable=False)
    folder_id = Column(String, nullable=False)
    thread_id = Column(String, nullable=True)

    sender = Column(String, nullable=False)
    recipient = Column(String, nullable=True)
    subject = Column(String, nullable=False)
    body = Column(Text, nullable=False)
    message_text = Column(Text, nullable=True)
    needs_review = Column(Boolean, default=False, nullable=True)
    facts_extracted_at = Column(DateTime, nullable=True)

    received_at = Column(DateTime, nullable=True)

    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False
    )

    status = Column(
        String,
        default="pending",
        nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "message_id",
            name="unique_account_message"
        ),
    )


class EmailClassificationRecord(Base):
    __tablename__ = "email_classifications"

    id = Column(Integer, primary_key=True, index=True)

    email_id = Column(
        Integer,
        ForeignKey("emails.id"),
        nullable=False,
        unique=True
    )

    category = Column(String, nullable=False)
    intent = Column(Text, nullable=False)
    priority = Column(String, nullable=False)
    requires_response = Column(Boolean, nullable=False)
    summary = Column(Text, nullable=False)

    model_used = Column(String, nullable=False)

    classified_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False
    )


class ConversationStateRecord(Base):
    __tablename__ = "conversation_states"

    id = Column(Integer, primary_key=True, index=True)

    account_id = Column(String, nullable=False)
    thread_id = Column(String, nullable=False)

    last_message_id = Column(String, nullable=False)

    state = Column(JSON, nullable=False)

    model_used = Column(String, nullable=False)

    version = Column(Integer, default=1, nullable=False)

    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False
    )

    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "thread_id",
            name="unique_account_conversation"
        ),
    )

class DealFactRecord(Base):
    __tablename__ = "deal_facts"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(String, nullable=False, index=True)
    thread_id = Column(String, nullable=False, index=True)

    # The email this fact comes from.
    email_id = Column(Integer, ForeignKey("emails.id"), nullable=False)
    quote = Column(Text, nullable=False)

    # "customer" or "company", taken from the email, not from Claude.
    stated_by = Column(String, nullable=False)

    field = Column(String, nullable=False)
    
    product = Column(String, nullable=True)

    value = Column(Text, nullable=False)
    amount = Column(Float, nullable=True)
    amount_max = Column(Float, nullable=True)
    unit = Column(String, nullable=True)
    currency = Column(String, nullable=True)

    model_used = Column(String, nullable=False)

    extracted_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False
    )


class ReplyDraftRecord(Base):
    __tablename__ = "reply_drafts"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(String, nullable=False, index=True)
    thread_id = Column(String, nullable=False, index=True)

    # The customer message this draft answers.
    answers_message_id = Column(String, nullable=False)

    contact_type = Column(String, nullable=False)
    urgency = Column(String, nullable=False)
    urgency_reason = Column(Text, nullable=False)
    customer_wants = Column(Text, nullable=False)
    missing_information = Column(JSON, nullable=False)
    points_to_check = Column(JSON, nullable=False)
    draft = Column(Text, nullable=False)

    # Problems found by code, such as a number that is in no email.
    warnings = Column(JSON, nullable=False)

    # waiting, sent or dismissed
    status = Column(String, default="waiting", nullable=False)

    # What the person really sent, to compare with the draft later.
    final_reply = Column(Text, nullable=True)
    handled_at = Column(DateTime, nullable=True)

    model_used = Column(String, nullable=False)

    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False
    )


class OutboxJob(Base):
    __tablename__ = "outbox_jobs"
    id = Column(String, primary_key=True)
    request_key = Column(String, unique=True, nullable=False)
    draft_id = Column(Integer, nullable=False, index=True)
    actor = Column(String, nullable=False)
    account_id = Column(String, nullable=False)
    thread_id = Column(String, nullable=False)
    expected_message_id = Column(String, nullable=False)
    reply_message_id = Column(String, nullable=False)
    from_address = Column(String, nullable=False)
    to_address = Column(String, nullable=False)
    subject = Column(Text, nullable=False)
    text = Column(Text, nullable=False)
    status = Column(String, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False)
    due_at = Column(DateTime, nullable=False, index=True)
    attempted_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    provider_message_id = Column(String, nullable=True)
    problem = Column(Text, nullable=True)


class PriceRecord(Base):
    """One product of the price list. Prices are EXW, net, in EUR."""
    __tablename__ = "prices"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String, nullable=False)
    name = Column(String, nullable=False)
    units_per_case = Column(Integer, nullable=True)

    # A pack such as "12x24", when it is not a single number.
    case_text = Column(String, nullable=False)
    cases_per_pallet = Column(Integer, nullable=True)

    # Empty means "on request".
    unit_price = Column(Float, nullable=True)
    updated_at = Column(DateTime, nullable=False)


class UserRecord(Base):
    """Someone who can sign in. Added with: python -m app.users add"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, nullable=False, unique=True)
    password_hash = Column(String, nullable=False)

    # Goes up when the password changes, which ends all older logins.
    session_version = Column(Integer, nullable=False)
    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False
    )


class SignupTicket(Base):
    """Short-lived server-side proof of Zoho consent, consumed at account creation."""
    __tablename__ = "signup_tickets"
    digest = Column(String(64), primary_key=True)
    company = Column(String(100), nullable=False)
    email = Column(String(254), nullable=False)
    account_id = Column(String(255), nullable=False)
    access_token = Column(Text, nullable=False)
    refresh_token = Column(Text, nullable=False)
    access_expires_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)


class WorkspaceRecord(Base):
    __tablename__ = "workspaces"
    id = Column(String(32), primary_key=True)
    name = Column(String(100), nullable=False)
    addresses = Column(JSON, nullable=False)


class Membership(Base):
    __tablename__ = "workspace_memberships"
    workspace_id = Column(String(32), ForeignKey("workspaces.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True, index=True)
    role = Column(String(10), nullable=False)


class Invitation(Base):
    __tablename__ = "workspace_invitations"
    id = Column(String(32), primary_key=True)
    workspace_id = Column(String(32), ForeignKey("workspaces.id"), nullable=False)
    email = Column(String(254), nullable=False)
    role = Column(String(10), nullable=False)
    digest = Column(String(64), unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    __table_args__ = (UniqueConstraint("workspace_id", "email"),)


class MailboxOwner(Base):
    __tablename__ = "workspace_mailboxes"
    account_id = Column(String(255), primary_key=True)
    workspace_id = Column(String(32), ForeignKey("workspaces.id"), nullable=False)


class AttachmentRecord(Base):
    """A file of an email. Only its text is kept, not the file itself."""
    __tablename__ = "attachments"

    id = Column(Integer, primary_key=True, index=True)
    email_id = Column(
        Integer, ForeignKey("emails.id"), nullable=False, index=True
    )
    zoho_id = Column(String, nullable=False)
    name = Column(String, nullable=False)
    size = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)

    # Read by Claude from a scan or photo, so numbers can be misread.
    from_scan = Column(Boolean, nullable=False)

    # Why the file could not be read, otherwise empty.
    problem = Column(String, nullable=False)
    created_at = Column(DateTime, nullable=False)


class AttachmentCheck(Base):
    """Remembers which emails were already checked for files."""
    __tablename__ = "attachment_checks"

    email_id = Column(Integer, ForeignKey("emails.id"), primary_key=True)
    attempts = Column(Integer, nullable=False)
    done = Column(Boolean, nullable=False)


class DealOutcomeRecord(Base):
    """Won or lost, decided by a person. The other stages are worked out."""
    __tablename__ = "deal_outcomes"

    account_id = Column(String, primary_key=True)
    thread_id = Column(String, primary_key=True)
    outcome = Column(String, nullable=False)
    decided_at = Column(DateTime, nullable=False)


class CatalogRecord(Base):
    """The uploaded catalog. There is at most one."""
    __tablename__ = "catalog"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)

    # Kept here and not in a folder, so it cannot end up on GitHub.
    content = Column(LargeBinary, nullable=False)
    pages = Column(Integer, nullable=False)
    unread_pages = Column(JSON, nullable=False)
    empty_pages = Column(JSON, nullable=False)
    left_out = Column(Integer, nullable=False)
    uploaded_at = Column(DateTime, nullable=False)


class CatalogProductRecord(Base):
    __tablename__ = "catalog_products"

    id = Column(Integer, primary_key=True)
    category = Column(String, nullable=False)
    name = Column(String, nullable=False)
    details = Column(Text, nullable=False)
    page = Column(Integer, nullable=True)

    # "file": read from the catalog. "added": added by a person.
    # "ignored": a request the person does not want to see again.
    source = Column(String, nullable=False)
