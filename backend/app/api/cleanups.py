import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import CurrentUser
from app.api.connections import CLEANUP_ROLE_ARN, ConnectionOut, MyConnection, RoleIn, describe
from app.cleanup.run import APPROVAL_LIFETIME, cleanup_details
from app.cleanup.words import CLEANUPS
from app.config import settings
from app.database import Db
from app.models import AuditEntry, AwsConnection, Cleanup, Finding, User
from app.services import audit
from app.services.attempts import check_attempts, clear_attempts
from app.services.passwords import password_matches
from app.services.rupees import latest_rate, to_rupees

router = APIRouter()


class CleanupOut(BaseModel):
    """Everything a person should know before they approve."""

    id: uuid.UUID
    status: str
    error: str | None
    expires_at: datetime
    ask: str
    approve: str
    can_undo: bool
    undo: str
    resource_id: str
    resource_name: str | None
    region: str
    aws_account_id: str
    rupees_per_month: int
    is_upper_bound: bool


class ApproveIn(BaseModel):
    password: Annotated[str, Field(max_length=128)] = ""


class HistoryEntry(BaseModel):
    id: int
    at: datetime
    actor: str
    what: str
    rupees_per_month: int | None


def _describe(db: Session, cleanup: Cleanup) -> CleanupOut:
    finding = db.get(Finding, cleanup.finding_id)
    connection = db.get(AwsConnection, finding.connection_id)
    words = CLEANUPS[finding.rule]
    return CleanupOut(
        id=cleanup.id,
        status=cleanup.status,
        error=cleanup.error,
        expires_at=cleanup.expires_at,
        ask=words.ask,
        approve=words.approve,
        can_undo=words.can_undo,
        undo=words.undo,
        resource_id=finding.resource_id,
        resource_name=finding.resource_name,
        region=finding.region,
        aws_account_id=connection.aws_account_id,
        rupees_per_month=to_rupees(finding.monthly_cost_usd, latest_rate(db)),
        is_upper_bound=finding.is_upper_bound,
    )


def get_my_cleanup(cleanup_id: uuid.UUID, user: CurrentUser, db: Db) -> Cleanup:
    cleanup = db.scalar(
        select(Cleanup)
        .where(Cleanup.id == cleanup_id, Cleanup.requested_by == user.id)
        .with_for_update()  # so an approval and a cancel cannot both win
    )
    if not cleanup:
        raise HTTPException(404, "Cleanup not found.")
    return cleanup


MyCleanup = Annotated[Cleanup, Depends(get_my_cleanup)]


@router.post("/findings/{finding_id}/cleanup", status_code=201)
def prepare_cleanup(finding_id: uuid.UUID, user: CurrentUser, db: Db) -> CleanupOut:
    """Show what would happen. Nothing happens in AWS until it is approved."""
    row = db.execute(
        select(Finding, AwsConnection)
        .join(AwsConnection, AwsConnection.id == Finding.connection_id)
        .where(
            Finding.id == finding_id,
            AwsConnection.user_id == user.id,
            AwsConnection.status != "disconnected",
        )
        .with_for_update(of=Finding)  # opening it twice at once must not make two requests
    ).first()
    if not row:
        raise HTTPException(404, "Finding not found.")
    finding, connection = row
    if finding.status != "open":
        raise HTTPException(409, "This is not on your list any more.")
    if finding.rule not in CLEANUPS:
        raise HTTPException(409, "We can only give advice for this one.")
    if connection.cleanup_status != "active":
        raise HTTPException(409, "Switch cleanup on for this AWS account first.")
    if image := finding.evidence.get("used_by_image"):
        raise HTTPException(409, f"The machine image {image} needs this snapshot, so keep it.")

    cleanup = db.scalar(
        select(Cleanup).where(
            Cleanup.finding_id == finding.id,
            Cleanup.status.in_(("awaiting_approval", "approved", "running")),
        )
    )
    if cleanup and cleanup.status != "awaiting_approval":
        raise HTTPException(409, "This is being cleaned up already.")
    if not cleanup:
        cleanup = Cleanup(
            finding_id=finding.id, requested_by=user.id, action=CLEANUPS[finding.rule].action
        )
        db.add(cleanup)
    cleanup.expires_at = datetime.now(UTC) + APPROVAL_LIFETIME
    db.commit()
    return _describe(db, cleanup)


def _confirm_password(db: Session, user: User, password: str) -> None:
    """Someone at a computer that was left logged in must not be able to delete things for good."""
    if not password:
        raise HTTPException(403, "Type your password to approve this.")
    key = f"approve:{user.id}"
    check_attempts(db, key, limit=5)
    if not password_matches(password, user.password_hash):
        raise HTTPException(403, "Wrong password. Nothing was changed.")
    clear_attempts(db, key)


@router.post("/cleanups/{cleanup_id}/approve", status_code=202)
def approve(
    cleanup: MyCleanup, user: CurrentUser, db: Db, body: ApproveIn | None = None
) -> CleanupOut:
    finding = db.get(Finding, cleanup.finding_id)
    if not CLEANUPS[finding.rule].can_undo:
        _confirm_password(db, user, body.password if body else "")
        db.refresh(cleanup, with_for_update=True)  # counting the attempt let go of the lock
        db.refresh(finding)
    if cleanup.status != "awaiting_approval":
        raise HTTPException(409, "This request is not waiting for approval any more.")
    if cleanup.expires_at < datetime.now(UTC):
        cleanup.status = "expired"
        db.commit()
        raise HTTPException(409, "This request is more than 15 minutes old. Please start again.")
    if finding.status != "open":
        raise HTTPException(409, "This is not on your list any more, or you marked it as needed.")
    cleanup.status = "approved"
    cleanup.approved_at = datetime.now(UTC)
    _record(db, cleanup, user, "cleanup.approved")
    db.commit()
    return _describe(db, cleanup)


@router.post("/cleanups/{cleanup_id}/cancel")
def cancel(cleanup: MyCleanup, user: CurrentUser, db: Db) -> CleanupOut:
    if cleanup.status not in ("awaiting_approval", "approved"):
        raise HTTPException(409, "It is too late to cancel this.")
    if cleanup.status == "approved":  # looking at a request and closing it is not history
        _record(db, cleanup, user, "cleanup.cancelled")
    cleanup.status = "cancelled"
    db.commit()
    return _describe(db, cleanup)


def _record(db: Session, cleanup: Cleanup, user: User, event: str) -> None:
    finding = db.get(Finding, cleanup.finding_id)
    connection = db.get(AwsConnection, finding.connection_id)
    audit.record(db, user.id, "user", event, cleanup.id, **cleanup_details(finding, connection))


@router.get("/cleanups/{cleanup_id}")
def get_cleanup(cleanup: MyCleanup, db: Db) -> CleanupOut:
    return _describe(db, cleanup)


@router.put("/connections/{connection_id}/cleanup-role", status_code=202)
def switch_cleanup_on(body: RoleIn, connection: MyConnection, db: Db) -> ConnectionOut:
    """Save the role. The cleanup worker then tests it, because the API holds no AWS keys."""
    if not settings.cleanup_principal_arn:
        raise HTTPException(409, "Cleanup is not available here yet.")
    if connection.status != "active":
        raise HTTPException(409, "Connect this AWS account first.")
    match = CLEANUP_ROLE_ARN.fullmatch(body.role_arn)
    if not match:
        raise HTTPException(
            400, "That does not look right. It should end with :role/CloudCostGuardCleanup"
        )
    if match.group(1) != connection.aws_account_id:
        raise HTTPException(400, f"This role is not in AWS account {connection.aws_account_id}.")
    connection.cleanup_role_arn = body.role_arn
    connection.cleanup_status = "pending"
    connection.cleanup_error = None
    db.commit()
    return describe(db, connection)


@router.delete("/connections/{connection_id}/cleanup-role")
def switch_cleanup_off(connection: MyConnection, user: CurrentUser, db: Db) -> ConnectionOut:
    if connection.cleanup_status == "active":
        audit.record(
            db,
            user.id,
            "user",
            "cleanup_role.off",
            connection.id,
            account=connection.aws_account_id,
        )
    connection.cleanup_status = "off"
    connection.cleanup_role_arn = None
    connection.cleanup_error = None
    db.commit()
    return describe(db, connection)


@router.get("/audit-log")
def history(
    user: CurrentUser, db: Db, before: Annotated[int | None, Query(ge=1, lt=2**63)] = None
) -> list[HistoryEntry]:
    """The newest 50 entries, or the 50 before the entry with this ID."""
    mine = select(AuditEntry).where(AuditEntry.user_id == user.id)
    if before:
        mine = mine.where(AuditEntry.id < before)
    rate = latest_rate(db)
    return [
        HistoryEntry(
            id=entry.id,
            at=entry.at,
            actor=entry.actor,
            what=audit.describe(entry),
            rupees_per_month=to_rupees(entry.details["usd_month"], rate)
            if entry.event == "cleanup.succeeded"
            else None,
        )
        for entry in db.scalars(mine.order_by(AuditEntry.id.desc()).limit(50))
    ]
