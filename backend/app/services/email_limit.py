"""Keeps us under the 500 emails a day that Gmail allows. Above that, it blocks the account."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import EmailHour

# Alerts stop first, so that people can still sign up and reset their password.
ALERTS = 300
ACCOUNTS = 450


def book_email(db: Session, limit: int) -> bool:
    """Count one email. Returns False when the last 24 hours already hold `limit` of them.

    Gmail does not start again at midnight, so neither do we.
    """
    hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    # One at a time, so two emails at the same moment cannot both take the last place.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended("emails", 0))))
    db.execute(delete(EmailHour).where(EmailHour.hour < hour - timedelta(hours=24)))
    room = (db.scalar(select(func.sum(EmailHour.sent))) or 0) < limit
    if room:
        db.execute(
            insert(EmailHour)
            .values(hour=hour, sent=1)
            .on_conflict_do_update(index_elements=["hour"], set_={"sent": EmailHour.sent + 1})
        )
    db.commit()
    return room
