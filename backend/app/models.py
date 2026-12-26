import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DateTime, FetchedValue, ForeignKey, LargeBinary, Numeric, Text
from sqlalchemy.dialects.postgresql import CITEXT, ENUM, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Timestamp = DateTime(timezone=True)


def _enum(name: str, *values: str) -> ENUM:
    return ENUM(*values, name=name, create_type=False)


class Base(DeclarativeBase):
    """Tables are created by the files in migrations/. These classes only describe them."""


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    email: Mapped[str] = mapped_column(CITEXT)
    # Both are empty until the person confirms their email and chooses them.
    password_hash: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(
        _enum("user_role", "user", "admin"), server_default=FetchedValue()
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(Timestamp)
    alerts_enabled: Mapped[bool] = mapped_column(server_default=FetchedValue())
    is_internal: Mapped[bool] = mapped_column(server_default=FetchedValue())
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())


class UserSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    expires_at: Mapped[datetime] = mapped_column(Timestamp)


class EmailToken(Base):
    __tablename__ = "email_tokens"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(Timestamp)
    used_at: Mapped[datetime | None] = mapped_column(Timestamp)


class Attempt(Base):
    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())


class EmailHour(Base):
    """How many emails we sent in one hour. It does not say to whom."""

    __tablename__ = "email_hours"

    hour: Mapped[datetime] = mapped_column(Timestamp, primary_key=True)
    sent: Mapped[int]


class AwsConnection(Base):
    __tablename__ = "aws_connections"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    aws_account_id: Mapped[str | None] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)
    scan_role_arn: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        _enum("connection_status", "pending", "active", "failed", "disconnected"),
        server_default=FetchedValue(),
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    cleanup_external_id: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
    cleanup_role_arn: Mapped[str | None] = mapped_column(Text)
    cleanup_status: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
    cleanup_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())


class FxRate(Base):
    __tablename__ = "fx_rates"

    rate_date: Mapped[date] = mapped_column(primary_key=True)
    usd_to_inr: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    source: Mapped[str] = mapped_column(Text)


class PriceCache(Base):
    __tablename__ = "price_cache"

    region: Mapped[str] = mapped_column(Text, primary_key=True)
    item: Mapped[str] = mapped_column(Text, primary_key=True)
    usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    fetched_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())


class Scan(Base):
    """One scan of one AWS account. Rows with status 'queued' are also the to-do list."""

    __tablename__ = "scans"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("aws_connections.id"))
    trigger: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        _enum("scan_status", "queued", "running", "succeeded", "partial", "failed"),
        server_default=FetchedValue(),
    )
    attempts: Mapped[int] = mapped_column(server_default=FetchedValue())
    queued_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    started_at: Mapped[datetime | None] = mapped_column(Timestamp)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp)
    region_errors: Mapped[dict] = mapped_column(JSONB, server_default=FetchedValue())


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("aws_connections.id"))
    rule: Mapped[str] = mapped_column(
        _enum(
            "waste_rule",
            "idle_ec2",
            "unattached_ebs",
            "unused_eip",
            "old_snapshot",
            "oversized_ec2",
        )
    )
    region: Mapped[str] = mapped_column(Text)
    resource_id: Mapped[str] = mapped_column(Text)
    resource_name: Mapped[str | None] = mapped_column(Text)
    monthly_cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    is_upper_bound: Mapped[bool] = mapped_column(server_default=FetchedValue())
    evidence: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(
        _enum("finding_status", "open", "dismissed", "resolved", "cleaned"),
        server_default=FetchedValue(),
    )
    first_seen_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    last_seen_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    closed_at: Mapped[datetime | None] = mapped_column(Timestamp)


class Alert(Base):
    """One email to one person, on one day."""

    __tablename__ = "alerts"

    # Also the code in the unsubscribe link, so it is never shown anywhere else.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    alert_date: Mapped[date]
    status: Mapped[str] = mapped_column(Text, server_default=FetchedValue())
    attempts: Mapped[int] = mapped_column(server_default=FetchedValue())
    next_try_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    sent_at: Mapped[datetime | None] = mapped_column(Timestamp)


class AlertFinding(Base):
    """Which findings were in which email. A finding is emailed only once."""

    __tablename__ = "alert_findings"

    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("alerts.id"), primary_key=True)
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id"), primary_key=True)


class Cleanup(Base):
    """One request to clean up one finding. Approved rows are also the cleanup worker's to-do list."""

    __tablename__ = "cleanups"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id"))
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(
        _enum(
            "cleanup_action",
            "stop_instance",
            "delete_volume",
            "release_address",
            "delete_snapshot",
        )
    )
    status: Mapped[str] = mapped_column(
        _enum(
            "cleanup_status",
            "awaiting_approval",
            "approved",
            "running",
            "succeeded",
            "failed",
            "cancelled",
            "expired",
        ),
        server_default=FetchedValue(),
    )
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    expires_at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    approved_at: Mapped[datetime | None] = mapped_column(Timestamp)
    started_at: Mapped[datetime | None] = mapped_column(Timestamp)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp)
    aws_request_id: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    saved_usd_month: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    saving_ended_at: Mapped[datetime | None] = mapped_column(Timestamp)


class AuditEntry(Base):
    """The database refuses to change or delete these."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(Timestamp, server_default=FetchedValue())
    user_id: Mapped[uuid.UUID | None]
    actor: Mapped[str] = mapped_column(Text)
    event: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[uuid.UUID | None]
    details: Mapped[dict] = mapped_column(JSONB)


class UserSavings(Base):
    """A view: the database works these numbers out each time they are read."""

    __tablename__ = "user_savings"

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    cleanups: Mapped[int]
    now_usd_month: Mapped[Decimal]
    so_far_usd: Mapped[Decimal]
    is_upper_bound: Mapped[bool]
