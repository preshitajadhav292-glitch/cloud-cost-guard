"""Removing personal data: when someone asks, and when it is no longer needed."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Attempt, Cleanup, EmailToken, User, UserSession
from app.services import audit
from app.services.attempts import WINDOW

UNFINISHED_SIGNUP = timedelta(days=7)


def delete_user(db: Session, user: User) -> bool:
    """Deletes the person and, through the database's own rules, everything that belongs to them.

    Only the history of changes stays, because nobody can delete that. It has no name or email.
    Returns False while a cleanup is going on, so that its result is always written down.
    """
    cleanups = select(Cleanup.status).where(Cleanup.requested_by == user.id).with_for_update()
    if {"approved", "running"} & set(db.scalars(cleanups)):
        db.rollback()
        return False
    # These rows count tries, and some of them hold the email address.
    db.execute(
        delete(Attempt).where(Attempt.key.endswith(f":{user.email.lower()}", autoescape=True))
    )
    audit.record(db, user.id, "user", "user.deleted", user.id)
    db.delete(user)
    db.commit()
    return True


def tidy_up(db: Session) -> None:
    """Deletes what has served its purpose. The scan worker calls this once an hour."""
    now = datetime.now(UTC)
    db.execute(delete(Attempt).where(Attempt.at < now - WINDOW))
    db.execute(delete(UserSession).where(UserSession.expires_at < now))
    db.execute(delete(EmailToken).where(EmailToken.expires_at < now))
    db.execute(
        delete(User).where(
            User.email_verified_at.is_(None),
            User.created_at < now - UNFINISHED_SIGNUP,
            User.id.not_in(select(EmailToken.user_id)),  # someone just asked for a new link
        )
    )
    db.commit()
