from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Attempt

WINDOW = timedelta(minutes=15)


def check_attempts(db: Session, key: str, limit: int) -> None:
    """Refuse when this key was used `limit` times in the last 15 minutes, else count it."""
    since = datetime.now(UTC) - WINDOW
    # One request per key at a time, so a burst of parallel requests cannot slip past the limit.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
    db.execute(delete(Attempt).where(Attempt.key == key, Attempt.at < since))
    used = db.scalar(select(func.count()).select_from(Attempt).where(Attempt.key == key))
    if used >= limit:
        raise HTTPException(429, "Too many attempts. Please wait 15 minutes and try again.")
    db.add(Attempt(key=key))
    db.commit()


def clear_attempts(db: Session, key: str) -> None:
    db.execute(delete(Attempt).where(Attempt.key == key))
