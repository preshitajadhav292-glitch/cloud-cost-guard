"""The to-do list of scans, kept in the scans table."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import AwsConnection, Scan

MAX_ATTEMPTS = 3
STUCK_AFTER = timedelta(minutes=30)
ACTIVE = Scan.status.in_(("queued", "running"))


def queue_scan(db: Session, connection: AwsConnection, trigger: str) -> bool:
    """Add a scan, unless this account already has one waiting or running."""
    added = db.scalar(
        insert(Scan)
        .values(connection_id=connection.id, trigger=trigger)
        .on_conflict_do_nothing(index_elements=["connection_id"], index_where=ACTIVE)
        .returning(Scan.id)
    )
    return added is not None


def queue_daily_scans(db: Session) -> int:
    active = select(AwsConnection).where(AwsConnection.status == "active")
    count = sum(queue_scan(db, connection, "daily") for connection in db.scalars(active).all())
    db.commit()
    return count


def retry_stuck_scans(db: Session) -> None:
    """A worker that crashed leaves its scan 'running' for ever. Queue it again, or give up."""
    stuck = (Scan.status == "running", Scan.started_at < datetime.now(UTC) - STUCK_AFTER)
    db.execute(
        update(Scan)
        .where(*stuck, Scan.attempts >= MAX_ATTEMPTS)
        .values(status="failed", finished_at=datetime.now(UTC))
    )
    db.execute(update(Scan).where(*stuck).values(status="queued"))
    db.commit()


def take_next_scan(db: Session) -> Scan | None:
    """Claim the oldest waiting scan. SKIP LOCKED keeps two workers off the same one."""
    scan = db.scalar(
        select(Scan)
        .where(Scan.status == "queued")
        .order_by(Scan.queued_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if scan:
        scan.status = "running"
        scan.attempts += 1
        scan.started_at = datetime.now(UTC)
    db.commit()
    return scan
