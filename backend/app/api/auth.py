import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import Db
from app.models import EmailToken, User, UserSession
from app.services import emails, forget, tokens
from app.services.attempts import check_attempts, clear_attempts
from app.services.email_limit import ACCOUNTS, book_email
from app.services.passwords import hash_password, password_matches

router = APIRouter()

COOKIE = "session"
NewPassword = Annotated[str, Field(min_length=10, max_length=128)]
Token = Annotated[str, Field(min_length=1, max_length=200)]


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=128)]


class EmailIn(BaseModel):
    email: EmailStr


class FinishSignupIn(BaseModel):
    token: Token
    full_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$"
        ),
    ]
    password: NewPassword


class ResetPasswordIn(BaseModel):
    token: Token
    password: NewPassword


class PasswordIn(BaseModel):
    password: Annotated[str, Field(max_length=128)]


class Message(BaseModel):
    message: str


class UserOut(BaseModel):
    """What the website may see. The password hash is never in here."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: str
    alerts_enabled: bool
    sample_data: bool = settings.sample_data


def get_current_user(db: Db, session: Annotated[str | None, Cookie()] = None) -> User:
    user = tokens.find_session_user(db, session) if session else None
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def confirm_password(db: Db, user: User, password: str) -> None:
    """Someone at a computer that was left logged in must not be able to delete things for good."""
    if not password:
        raise HTTPException(403, "Type your password to confirm this.")
    key = f"confirm:{user.id}"
    check_attempts(db, key, limit=5)
    if not password_matches(password, user.password_hash):
        raise HTTPException(403, "Wrong password. Nothing was changed.")
    clear_attempts(db, key)


def _cookie_options() -> dict:
    # httponly: page scripts cannot read it. samesite: other websites cannot send it for you.
    return {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax", "path": "/"}


def _limit_emails(db: Db, request: Request, purpose: str, email: str) -> None:
    """Counted for each visitor, so a stranger cannot use up the tries of the person themselves.

    The second, higher limit stops many visitors together from flooding one inbox.
    """
    check_attempts(db, f"{purpose}:{request.state.visitor}:{email.lower()}", limit=5)
    check_attempts(db, f"{purpose}-email:{email.lower()}", limit=20)
    # One visitor must not be able to use up the emails of a whole day.
    check_attempts(db, f"emails:{request.state.visitor}", limit=20)
    # Asked for every address, also unknown ones, so that the answer gives nothing away.
    if not book_email(db, ACCOUNTS):
        raise HTTPException(
            429, "We have sent as many emails as we can today. Please try again tomorrow."
        )


@router.post("/auth/signup", status_code=202)
def signup(body: EmailIn, request: Request, db: Db, background: BackgroundTasks) -> Message:
    """Only asks for the email. The rest is chosen after opening the link that we send there."""
    # A whole college can share one address, so the limits for an address are high.
    check_attempts(db, f"signup-ip:{request.state.visitor}", limit=100)
    _limit_emails(db, request, "signup", body.email)

    # The reply is the same for new and existing emails, so it does not reveal who has an account.
    reply = Message(message="Check your email for a link to finish signing up.")
    user = User(email=body.email)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        user = db.scalar(select(User).where(User.email == body.email))
        if not user:
            raise
        if user.email_verified_at:
            background.add_task(emails.send_already_registered, user.email)
            return reply

    token = tokens.create_email_token(db, user.id, "verify_email")
    db.commit()
    background.add_task(emails.send_verify_email, user.email, token)
    return reply


@router.post("/auth/verify-email")
def verify_email(body: FinishSignupIn, db: Db) -> Message:
    user = tokens.use_email_token(db, body.token, "verify_email")
    if user:
        db.refresh(user, with_for_update=True)  # two links opened at once must not both work
    # An older link must never change the password of an account that is already in use.
    if not user or user.email_verified_at:
        raise HTTPException(400, "This link has expired or was already used.")
    user.full_name = body.full_name
    user.password_hash = hash_password(body.password)
    user.email_verified_at = datetime.now(UTC)
    db.commit()
    return Message(message="Your account is ready. You can log in now.")


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Db) -> UserOut:
    ip = request.state.visitor
    account_key = f"login:{ip}:{body.email.lower()}"
    check_attempts(db, f"login-ip:{ip}", limit=200)
    check_attempts(db, account_key, limit=5)

    user = db.scalar(select(User).where(User.email == body.email))
    if not password_matches(body.password, user.password_hash if user else None):
        raise HTTPException(401, "Wrong email or password.")

    clear_attempts(db, account_key)
    token = tokens.create_session(db, user.id)
    db.commit()
    max_age = int(tokens.SESSION_LIFETIME.total_seconds())
    response.set_cookie(COOKIE, token, max_age=max_age, **_cookie_options())
    return UserOut.model_validate(user)


@router.post("/auth/logout", status_code=204)
def logout(response: Response, db: Db, session: Annotated[str | None, Cookie()] = None) -> None:
    if session:
        tokens.delete_session(db, session)
        db.commit()
    response.delete_cookie(COOKIE, **_cookie_options())


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(
    body: EmailIn, request: Request, db: Db, background: BackgroundTasks
) -> Message:
    check_attempts(db, f"forgot-ip:{request.state.visitor}", limit=20)
    _limit_emails(db, request, "forgot", body.email)

    user = db.scalar(select(User).where(User.email == body.email))
    if user and user.email_verified_at:
        token = tokens.create_email_token(db, user.id, "reset_password")
        db.commit()
        background.add_task(emails.send_reset_password, user.email, token)
    return Message(message="If this email has an account, a reset link is on its way.")


@router.post("/auth/reset-password")
def reset_password(body: ResetPasswordIn, db: Db) -> Message:
    user = tokens.use_email_token(db, body.token, "reset_password")
    if not user:
        raise HTTPException(400, "This link has expired or was already used.")
    user.password_hash = hash_password(body.password)
    # Log out everywhere and cancel other reset links, in case someone else had access.
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.execute(
        update(EmailToken)
        .where(EmailToken.user_id == user.id, EmailToken.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )
    db.commit()
    return Message(message="Your password is changed. Please log in.")


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/me/delete")
def delete_me(
    body: PasswordIn, user: CurrentUser, response: Response, db: Db, background: BackgroundTasks
) -> Message:
    confirm_password(db, user, body.password)
    email = user.email
    if not forget.delete_user(db, user):
        raise HTTPException(409, "A cleanup is going on. Please try again in a minute.")
    response.delete_cookie(COOKIE, **_cookie_options())
    if book_email(db, ACCOUNTS):
        background.add_task(emails.send_account_deleted, email)
    return Message(message="Your account and its data are deleted.")
