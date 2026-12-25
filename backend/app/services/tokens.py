import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import EmailToken, User, UserSession

SESSION_LIFETIME = timedelta(days=14)
EMAIL_LINK_LIFETIME = {
    "verify_email": timedelta(hours=24),
    "reset_password": timedelta(minutes=30),
}


def _hash(token: str) -> bytes:
    """Only this hash is stored, so a stolen database cannot be used to log in."""
    return hashlib.sha256(token.encode()).digest()


def create_session(db: Session, user_id: uuid.UUID) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=_hash(token),
            user_id=user_id,
            expires_at=datetime.now(UTC) + SESSION_LIFETIME,
        )
    )
    return token


def find_session_user(db: Session, token: str) -> User | None:
    return db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(UserSession.token_hash == _hash(token), UserSession.expires_at > datetime.now(UTC))
    )


def delete_session(db: Session, token: str) -> None:
    session = db.get(UserSession, _hash(token))
    if session:
        db.delete(session)


def create_email_token(db: Session, user_id: uuid.UUID, purpose: str) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        EmailToken(
            token_hash=_hash(token),
            user_id=user_id,
            purpose=purpose,
            expires_at=datetime.now(UTC) + EMAIL_LINK_LIFETIME[purpose],
        )
    )
    return token


def use_email_token(db: Session, token: str, purpose: str) -> User | None:
    """Mark the link as used and return its user. A link works only once."""
    now = datetime.now(UTC)
    user_id = db.scalar(
        update(EmailToken)
        .where(
            EmailToken.token_hash == _hash(token),
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
            EmailToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(EmailToken.user_id)
    )
    return db.get(User, user_id) if user_id else None
