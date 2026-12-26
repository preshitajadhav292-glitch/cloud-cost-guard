"""The to-do list of scans, kept in the scans table."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import AwsConnection, Scan
from app.services import india

MAX_ATTEMPTS = 3
STUCK_AFTER = timedelta(minutes=30)
WAIT_BETWEEN_TRIES = timedelta(minutes=10)
ACTIVE = Scan.status.in_(("queued", "running"))
# Spelled out to match the index scans_one_active_idx, for the reason given in run.py.
ACTIVE_INDEX = text("status IN ('queued', 'running')")


def queue_scan(db: Session, connection: AwsConnection, trigger: str) -> bool:
    """Add a scan, unless this account already has one waiting or running."""
    added = db.scalar(
        insert(Scan)
        .values(connection_id=connection.id, trigger=trigger)
        .on_conflict_do_nothing(index_elements=["connection_id"], index_where=ACTIVE_INDEX)
        .returning(Scan.id)
    )
    return added is not None


def do_not_wait(db: Session, connection: AwsConnection) -> None:
    """A failed daily scan is waiting for its next try, and someone just asked for it now."""
    db.execute(
        update(Scan)
        .where(
            Scan.connection_id == connection.id,
            Scan.status == "queued",
            Scan.queued_at > func.now(),
        )
        .values(queued_at=func.now())
    )


def queue_daily_scans(db: Session) -> int:
    """Queue every connected account that was not scanned since 2:00 AM India time.

    The worker calls this all the time, so a scan missed while it was off is caught up later.
    """
    scanned = select(Scan.connection_id).where(Scan.queued_at >= india.last_daily_scan_time())
    due = select(AwsConnection).where(
        AwsConnection.status == "active", AwsConnection.id.not_in(scanned)
    )
    count = sum(queue_scan(db, connection, "daily") for connection in db.scalars(due).all())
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


def put_back(db: Session, scan_id: uuid.UUID) -> None:
    """We were asked to stop halfway. The next worker starts this scan again straight away."""
    db.execute(
        update(Scan)
        .where(Scan.id == scan_id, Scan.status == "running")
        .values(status="queued", attempts=Scan.attempts - 1)
    )
    db.commit()


def try_again_later(db: Session, scan_id: uuid.UUID) -> bool:
    """A daily scan has nobody watching it, so it gets more tries, further apart each time."""
    again = db.scalar(
        update(Scan)
        .where(Scan.id == scan_id, Scan.trigger == "daily", Scan.attempts < MAX_ATTEMPTS)
        .values(status="queued", queued_at=func.now() + WAIT_BETWEEN_TRIES * Scan.attempts)
        .returning(Scan.id)
    )
    db.commit()
    return again is not None


def take_next_scan(db: Session) -> Scan | None:
    """Claim the oldest waiting scan. SKIP LOCKED keeps two workers off the same one."""
    scan = db.scalar(
        select(Scan)
        .where(Scan.status == "queued", Scan.queued_at <= datetime.now(UTC))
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
