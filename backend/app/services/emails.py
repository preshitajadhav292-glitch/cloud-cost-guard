import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

log = logging.getLogger(__name__)


def send_email(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_tls:
                smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        log.exception("Could not send email: %s", subject)


def _link(page: str, token: str) -> str:
    # The part after # stays in the browser, so the token never reaches web server logs.
    return f"{settings.frontend_origin}/{page}#token={token}"


def send_verify_email(to: str, token: str) -> None:
    send_email(
        to,
        "Confirm your email for Cloud Cost Guard",
        "Welcome to Cloud Cost Guard.\n\n"
        f"Confirm your email address here:\n{_link('verify-email', token)}\n\n"
        "The link works once, for 24 hours. If you did not sign up, ignore this email.\n",
    )


def send_already_registered(to: str) -> None:
    send_email(
        to,
        "You already have a Cloud Cost Guard account",
        "Someone, probably you, tried to sign up with this email address, "
        "but it already has an account.\n\n"
        f"Log in: {settings.frontend_origin}/login\n"
        f"Forgot your password: {settings.frontend_origin}/forgot-password\n",
    )


def send_reset_password(to: str, token: str) -> None:
    send_email(
        to,
        "Reset your Cloud Cost Guard password",
        f"Choose a new password here:\n{_link('reset-password', token)}\n\n"
        "The link works once, for 30 minutes. If you did not ask for this, ignore this email. "
        "Your password has not changed.\n",
    )
