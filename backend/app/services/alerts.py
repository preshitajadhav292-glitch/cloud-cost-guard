"""One email a day to each person, listing only waste that they have not been told about."""

import logging
import smtplib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as insert_or_skip
from sqlalchemy.orm import Session

from app.models import Alert, AlertFinding, AwsConnection, Finding, Scan, User
from app.services import emails, india
from app.services.email_limit import ALERTS, book_email
from app.services.explain import explain
from app.services.rupees import latest_rate, to_rupees

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
WAIT_BETWEEN_TRIES = timedelta(minutes=5)
WAIT_FOR_ROOM = timedelta(hours=1)


def prepare_alert(db: Session, user_id: uuid.UUID) -> None:
    """Called after each scan. Writes today's email on the to-do list if there is new waste."""
    user = db.get(User, user_id, populate_existing=True)
    if not user or not user.alerts_enabled:
        return

    mine = select(AwsConnection.id).where(
        AwsConnection.user_id == user_id, AwsConnection.status != "disconnected"
    )
    still_scanning = select(Scan.id).where(
        Scan.connection_id.in_(mine), Scan.status.in_(("queued", "running"))
    )
    if db.scalar(still_scanning.limit(1)):
        return  # the last scan to finish prepares one email for all accounts

    new = db.scalars(
        select(Finding.id).where(
            Finding.connection_id.in_(mine),
            Finding.status == "open",
            Finding.id.not_in(select(AlertFinding.finding_id)),
        )
    ).all()
    if not new:
        return
    alert_id = db.scalar(
        insert_or_skip(Alert)
        .values(user_id=user_id, alert_date=india.today())
        .on_conflict_do_nothing()
        .returning(Alert.id)
    )
    if alert_id:  # otherwise today's email exists already, and these wait for tomorrow's
        db.execute(
            insert(AlertFinding), [{"alert_id": alert_id, "finding_id": item} for item in new]
        )
    db.commit()


def send_next_alert(db: Session) -> bool:
    """Send one waiting email. Returns False when there is none, or no room for more today."""
    alert = db.scalar(
        select(Alert)
        .where(Alert.status == "pending", Alert.next_try_at <= datetime.now(UTC))
        .order_by(Alert.next_try_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if not alert:
        db.rollback()
        return False
    if alert.attempts >= MAX_ATTEMPTS:
        # Give up for today, and let these findings go into tomorrow's email.
        alert.status = "failed"
        db.execute(delete(AlertFinding).where(AlertFinding.alert_id == alert.id))
        db.commit()
        return True

    # Booked before sending: if this program stops halfway, the email is tried again later.
    alert.attempts += 1
    alert.next_try_at = datetime.now(UTC) + WAIT_BETWEEN_TRIES * alert.attempts
    db.commit()

    user = db.get(User, alert.user_id)
    findings = db.scalars(
        select(Finding)
        .join(AlertFinding, AlertFinding.finding_id == Finding.id)
        .join(AwsConnection, AwsConnection.id == Finding.connection_id)
        .where(
            AlertFinding.alert_id == alert.id,
            Finding.status == "open",
            AwsConnection.status != "disconnected",
        )
        .order_by(Finding.monthly_cost_usd.desc())
    ).all()
    if not user.alerts_enabled or not findings:
        db.delete(alert)  # switched off or dealt with in the meantime
        db.commit()
        return True

    if not book_email(db, ALERTS):
        # Not a failed try. It goes out when there is room again.
        alert.attempts -= 1
        alert.next_try_at = datetime.now(UTC) + WAIT_FOR_ROOM
        db.commit()
        log.warning("Too many emails today. Alert %s waits.", alert.id)
        return True

    rate = latest_rate(db)
    items = [
        emails.WasteItem(
            **explain(finding),
            name=finding.resource_name or finding.resource_id,
            region=finding.region,
            rupees=to_rupees(finding.monthly_cost_usd, rate),
            is_upper_bound=finding.is_upper_bound,
        )
        for finding in findings
    ]
    try:
        emails.send_waste_alert(user.email, user.full_name, items, str(alert.id))
    except (OSError, smtplib.SMTPException):
        log.exception("Alert for user %s was not sent, trying again later", user.id)
        return True
    alert.status = "sent"
    alert.sent_at = datetime.now(UTC)
    db.commit()
    return True
