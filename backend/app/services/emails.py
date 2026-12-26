import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

from app.config import settings
from app.services import gmail
from app.services.rupees import format_rupees

log = logging.getLogger(__name__)


MAX_ITEMS = 10


@dataclass
class WasteItem:
    title: str
    why: str
    kind: str
    name: str
    region: str
    rupees: int
    is_upper_bound: bool


def deliver(to: str, subject: str, body: str, **headers: str) -> None:
    """Hand one email to the mail server. Raises an error if that fails."""
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    message.set_content(body)
    if settings.gmail_client_id:
        gmail.send(message)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_tls:
                # Without this check, Python would accept a fake mail server too.
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
            smtp.send_message(message)
    log.info("Email sent")  # never to whom


def send_email(to: str, subject: str, body: str) -> None:
    """Send an email while someone waits for a page. A failure is logged, not shown."""
    try:
        deliver(to, subject, body)
    except (OSError, smtplib.SMTPException):
        log.exception("Could not send email: %s", subject)


def _link(page: str, token: str) -> str:
    # The part after # stays in the browser, so the token never reaches web server logs.
    return f"{settings.frontend_origin}/{page}#token={token}"


def send_verify_email(to: str, token: str) -> None:
    send_email(
        to,
        "Finish signing up for Cloud Cost Guard",
        "Welcome to Cloud Cost Guard.\n\n"
        f"Choose your name and password here:\n{_link('verify-email', token)}\n\n"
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


def send_account_deleted(to: str) -> None:
    send_email(
        to,
        "Your Cloud Cost Guard account is deleted",
        "Your account and its data are deleted, and we no longer look at your AWS account.\n\n"
        "One thing is left for you. In AWS, open CloudFormation and delete the stacks that you "
        "made for Cloud Cost Guard. That removes our roles from your account.\n\n"
        "If you did not do this, someone knows your password. Change it wherever you use it.\n",
    )


def send_waste_alert(to: str, name: str, items: list[WasteItem], unsubscribe_token: str) -> None:
    total = format_rupees(sum(item.rupees for item in items))
    things = "1 new thing" if len(items) == 1 else f"{len(items)} new things"
    lines = [
        f"Hello {name},",
        "",
        *(
            ["SAMPLE DATA: this comes from a pretend AWS account.", ""]
            if settings.sample_data
            else []
        ),
        f"We found {things} in AWS that you pay for but may not need.",
        f"Cost: up to {total} a month at AWS list price.",
        "",
    ]
    for item in items[:MAX_ITEMS]:
        price = ("up to " if item.is_upper_bound else "") + format_rupees(item.rupees)
        lines += [
            f"* {item.title}: {price} a month",
            f"  {item.why}",
            f"  {item.name} ({item.kind}, {item.region})",
            "",
        ]
    if len(items) > MAX_ITEMS:
        lines += [f"And {len(items) - MAX_ITEMS} more on your dashboard.", ""]
    unsubscribe = _link("unsubscribe", unsubscribe_token)
    lines += [
        f"See the full list: {settings.frontend_origin}/dashboard",
        'If you need one of these, choose "I need this" there and we will stop counting it.',
        "",
        f"Stop these emails: {unsubscribe}",
        "",
    ]
    deliver(
        to,
        ("[Sample data] " if settings.sample_data else "")
        + f"New AWS waste: up to {total} a month",
        "\n".join(lines),
        List_Unsubscribe=f"<{unsubscribe}>",
    )
