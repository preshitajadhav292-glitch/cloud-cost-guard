"""One approved cleanup: look again, get a pass for exactly one thing, act, write it down."""

import logging
from datetime import UTC, datetime, timedelta

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aws.access import (
    AWS_CONFIG,
    RoleProblem,
    check_role_needs_external_id,
    open_cleanup_session,
)
from app.cleanup.actions import ACTIONS, READ_ACTIONS, CleanupStopped
from app.cleanup.words import CLEANUPS
from app.models import AwsConnection, Cleanup, Finding
from app.services import audit

log = logging.getLogger(__name__)

APPROVAL_LIFETIME = timedelta(minutes=15)
STUCK_AFTER = timedelta(minutes=10)


def cleanup_details(finding: Finding, connection: AwsConnection) -> dict[str, str | None]:
    """What the history keeps about a cleanup."""
    words = CLEANUPS[finding.rule]
    return {
        "account": connection.aws_account_id,
        "region": finding.region,
        "resource_id": finding.resource_id,
        "name": finding.resource_name,
        "ask": words.ask,
        "done": words.done,
        "usd_month": str(finding.monthly_cost_usd),
    }


def take_next_cleanup(db: Session) -> Cleanup | None:
    cleanup = db.scalar(
        select(Cleanup)
        .where(Cleanup.status == "approved")
        .order_by(Cleanup.approved_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if cleanup:
        cleanup.status = "running"
        cleanup.started_at = datetime.now(UTC)
    db.commit()
    return cleanup


def _fail(db: Session, cleanup: Cleanup, message: str) -> None:
    finding = db.get(Finding, cleanup.finding_id)
    connection = db.get(AwsConnection, finding.connection_id)
    cleanup.status = "failed"
    cleanup.error = message
    cleanup.finished_at = datetime.now(UTC)
    audit.record(
        db,
        cleanup.requested_by,
        "system",
        "cleanup.failed",
        cleanup.id,
        **cleanup_details(finding, connection),
        error=message,
    )
    db.commit()


def give_up_on_stuck_cleanups(db: Session) -> None:
    """If this program stopped halfway, we cannot know if AWS acted. Say so, and never repeat it."""
    stuck = select(Cleanup).where(
        Cleanup.status == "running", Cleanup.started_at < datetime.now(UTC) - STUCK_AFTER
    )
    for cleanup in db.scalars(stuck.with_for_update(skip_locked=True)).all():
        _fail(db, cleanup, "We were interrupted. Scan again to see if it is still there.")
    db.commit()


def _explain(error: ClientError) -> str:
    code = error.response["Error"]["Code"]
    if code.endswith(".NotFound"):
        return "It is already gone."
    if code == "UnauthorizedOperation":
        return "AWS did not allow it. It may be protected, or the cleanup role was changed."
    return f"AWS refused ({code}). Nothing was changed."


def _clean_up(db: Session, cleanup: Cleanup, finding: Finding, connection: AwsConnection) -> str:
    """Returns the request ID that AWS gave us, which proves what was done."""
    if connection.status != "active" or connection.cleanup_status != "active":
        raise CleanupStopped("Cleanup is switched off for this account.")
    if cleanup.approved_at < datetime.now(UTC) - APPROVAL_LIFETIME:
        raise CleanupStopped("Your approval was more than 15 minutes old. Please approve it again.")
    if finding.status != "open":
        raise CleanupStopped("It is not on your list any more, or you marked it as needed.")
    action = ACTIONS[cleanup.action]
    region, item = finding.region, finding.resource_id

    looking = open_cleanup_session(connection, READ_ACTIONS)
    try:
        action.check(
            looking.client("ec2", region_name=region, config=AWS_CONFIG),
            looking.client("cloudwatch", region_name=region, config=AWS_CONFIG),
            item,
            datetime.now(UTC),
        )
    except BotoCoreError as error:
        raise CleanupStopped("We could not reach AWS. Nothing was changed.") from error

    arn = action.arn.format(region=region, account=connection.aws_account_id, id=item)
    acting = open_cleanup_session(connection, [action.permission], arn)
    answer = action.run(acting.client("ec2", region_name=region, config=AWS_CONFIG), item)
    return answer["ResponseMetadata"]["RequestId"]


def run_cleanup(db: Session, cleanup: Cleanup) -> None:
    finding = db.get(Finding, cleanup.finding_id, populate_existing=True)
    connection = db.get(AwsConnection, finding.connection_id, populate_existing=True)
    try:
        request_id = _clean_up(db, cleanup, finding, connection)
    except (CleanupStopped, RoleProblem) as problem:
        return _fail(db, cleanup, str(problem))
    except ClientError as error:
        log.warning("Cleanup %s was refused: %s", cleanup.id, error)
        return _fail(db, cleanup, _explain(error))
    except BotoCoreError:
        log.exception("Cleanup %s lost its connection to AWS", cleanup.id)
        return _fail(db, cleanup, "We lost the connection to AWS. Scan again to see what happened.")

    now = datetime.now(UTC)
    cleanup.status = "succeeded"
    cleanup.finished_at = now
    cleanup.aws_request_id = request_id
    cleanup.saved_usd_month = finding.monthly_cost_usd
    finding.status = "cleaned"
    finding.closed_at = now
    audit.record(
        db,
        cleanup.requested_by,
        "system",
        "cleanup.succeeded",
        cleanup.id,
        **cleanup_details(finding, connection),
        aws_request_id=request_id,
    )
    db.commit()


def check_next_role(db: Session) -> bool:
    """Test a cleanup role that a user just added. Returns False when there is none."""
    connection = db.scalar(
        select(AwsConnection)
        .where(AwsConnection.cleanup_status == "pending", AwsConnection.status == "active")
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if not connection:
        db.rollback()
        return False
    try:
        open_cleanup_session(connection, READ_ACTIONS)
        check_role_needs_external_id(connection.cleanup_role_arn)
    except RoleProblem as problem:
        connection.cleanup_status, connection.cleanup_error = "failed", str(problem)
    except (ClientError, BotoCoreError):
        log.exception("Could not test the cleanup role of connection %s", connection.id)
        connection.cleanup_status = "failed"
        connection.cleanup_error = "We could not reach AWS. Please try again."
    else:
        connection.cleanup_status, connection.cleanup_error = "active", None
        audit.record(
            db,
            connection.user_id,
            "user",
            "cleanup_role.on",
            connection.id,
            account=connection.aws_account_id,
        )
    db.commit()
    return True
