"""One scan of one AWS account, from borrowing the role to saving what was found."""

import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.aws.access import (
    AWS_CONFIG,
    HOME_REGION,
    RoleProblem,
    check_role_needs_code,
    open_scan_session,
)
from app.database import new_session
from app.models import AwsConnection, Cleanup, Finding, Scan
from app.scanner.prices import get_price
from app.scanner.rules import CHECKS, PriceMissing, Waste
from app.services import audit
from app.services.rupees import refresh_rate
from app.workers import stop

log = logging.getLogger(__name__)

REGIONS_AT_ONCE = 4
TIME_LIMIT = 15 * 60  # seconds. One huge account must not keep everyone else waiting.
making_client = Lock()  # boto3 can use clients in many threads, but not create them there

LIVE = Finding.status.in_(("open", "dismissed"))
# The same rule, spelled out to match the database index findings_live_idx. With LIVE, the values
# travel separately, and after about ten saves PostgreSQL can no longer tell which index is meant.
LIVE_INDEX = text("status IN ('open', 'dismissed')")


def _save(
    db: Session, connection: AwsConnection, region: str, found: list[Waste], looked_at: datetime
) -> None:
    """Add new waste. Waste we already know about is updated, not added again."""
    # Cleaned up after we looked, so AWS still showed it to us as waste.
    just_cleaned = db.scalars(
        select(Finding.resource_id).where(
            Finding.connection_id == connection.id,
            Finding.region == region,
            Finding.status == "cleaned",
            Finding.closed_at >= looked_at,
        )
    ).all()
    for waste in found:
        if waste.resource_id in just_cleaned:
            continue
        changing = {
            "resource_name": waste.name,
            "monthly_cost_usd": waste.monthly_usd,
            "is_upper_bound": waste.is_upper_bound,
            "evidence": waste.evidence,
            "last_seen_at": func.now(),
        }
        db.execute(
            insert(Finding)
            .values(
                connection_id=connection.id,
                rule=waste.rule,
                region=region,
                resource_id=waste.resource_id,
                **changing,
            )
            .on_conflict_do_update(
                index_elements=["connection_id", "region", "resource_id", "rule"],
                index_where=LIVE_INDEX,
                set_=changing,
            )
        )


def _close_gone(
    db: Session, connection: AwsConnection, region: str, rule: str, still_there: set[str]
) -> None:
    """Waste that this check no longer sees has been dealt with."""
    db.execute(
        update(Finding)
        .where(
            Finding.connection_id == connection.id,
            Finding.region == region,
            Finding.rule == rule,
            LIVE,
            Finding.resource_id.not_in(still_there),
        )
        .values(status="resolved", closed_at=func.now())
    )


def _end_savings_of_restarted_servers(
    db: Session, connection: AwsConnection, ec2, region: str
) -> None:
    """A server that someone started again costs money again, so its saving stops."""
    rows = db.execute(
        select(Cleanup, Finding)
        .join(Finding, Finding.id == Cleanup.finding_id)
        .where(
            Finding.connection_id == connection.id,
            Finding.region == region,
            Cleanup.action == "stop_instance",
            Cleanup.status == "succeeded",
            Cleanup.saving_ended_at.is_(None),
        )
    ).all()
    if not rows:
        return
    filters = [
        # A filter, unlike a list of IDs, does not fail when one server no longer exists.
        {"Name": "instance-id", "Values": [finding.resource_id for _, finding in rows]},
        {"Name": "instance-state-name", "Values": ["running"]},
    ]
    running = {
        server["InstanceId"]
        for page in ec2.get_paginator("describe_instances").paginate(Filters=filters)
        for reservation in page["Reservations"]
        for server in reservation["Instances"]
    }
    for cleanup, finding in rows:
        if finding.resource_id in running:
            cleanup.saving_ended_at = datetime.now(UTC)
            audit.record(
                db,
                connection.user_id,
                "system",
                "saving.ended",
                cleanup.id,
                account=connection.aws_account_id,
                resource_id=finding.resource_id,
                name=finding.resource_name,
            )
    db.commit()


class OutOfTime(Exception):
    """This scan took too long. What it found so far is kept."""


def _limit_time(session) -> None:
    end = time.monotonic() + TIME_LIMIT

    def check(**_) -> None:
        if time.monotonic() > end:
            raise OutOfTime

    session.events.register("before-call", check)  # runs before every question to AWS


def _scan_region(connection_id: uuid.UUID, session, pricing, region: str) -> list[str]:
    """Runs in a thread of its own, so it needs its own database session."""
    with new_session() as db:
        connection = db.get(AwsConnection, connection_id)
        if not connection:
            return []  # its owner deleted their account during the scan
        try:
            return _look_and_save(db, connection, session, pricing, region)
        except OutOfTime:
            log.warning("No time left for %s", region)
            return ["out of time"]


def _look_and_save(
    db: Session, connection: AwsConnection, session, pricing, region: str
) -> list[str]:
    with making_client:
        ec2 = session.client("ec2", region_name=region, config=AWS_CONFIG)
        cloudwatch = session.client("cloudwatch", region_name=region, config=AWS_CONFIG)
    problems = []
    for check, rules in CHECKS:
        stop.check()
        looked_at = datetime.now(UTC)
        try:
            found = list(
                check(ec2, cloudwatch, lambda item: get_price(db, pricing, region, item), looked_at)
            )
        except (ClientError, BotoCoreError, PriceMissing) as error:
            log.warning("%s failed in %s: %s", check.__name__, region, error)
            problems.append(f"{check.__name__}: {type(error).__name__}")
            continue
        _save(db, connection, region, found, looked_at)
        for rule in rules:
            still_there = {waste.resource_id for waste in found if waste.rule == rule}
            _close_gone(db, connection, region, rule, still_there)
        db.commit()
    try:
        _end_savings_of_restarted_servers(db, connection, ec2, region)
    except (ClientError, BotoCoreError) as error:
        log.warning("Could not check stopped servers in %s: %s", region, error)
        problems.append(f"savings: {type(error).__name__}")
    return problems


def _regions(session) -> list[str]:
    ec2 = session.client("ec2", region_name=HOME_REGION, config=AWS_CONFIG)
    return [region["RegionName"] for region in ec2.describe_regions()["Regions"]]


def run_scan(db: Session, scan: Scan) -> None:
    connection = db.get(AwsConnection, scan.connection_id)
    try:
        session = open_scan_session(connection)
        if connection.status != "active":
            check_role_needs_code(connection.scan_role_arn, "scan")
    except RoleProblem as problem:
        db.refresh(connection, with_for_update=True)
        if connection.status != "disconnected":
            connection.status = "failed"
            connection.last_error = str(problem)
        scan.status = "failed"
        scan.finished_at = datetime.now(UTC)
        db.commit()
        return
    # Someone may have disconnected the account while we waited for AWS. Leave it that way.
    db.refresh(connection, with_for_update=True)
    if connection.status == "disconnected":
        scan.status = "failed"
        scan.finished_at = datetime.now(UTC)
        db.commit()
        return
    if connection.status != "active":
        audit.record(
            db,
            connection.user_id,
            "user",
            "account.connected",
            connection.id,
            account=connection.aws_account_id,
        )
    connection.status = "active"
    connection.last_error = None
    db.commit()

    refresh_rate(db)
    _limit_time(session)
    pricing = session.client("pricing", region_name=HOME_REGION, config=AWS_CONFIG)
    regions = _regions(session)
    # AWS limits how fast we may ask in each region separately, so several at once is fine.
    with ThreadPoolExecutor(REGIONS_AT_ONCE) as pool:
        jobs = [
            pool.submit(_scan_region, scan.connection_id, session, pricing, region)
            for region in regions
        ]
        try:
            results = [job.result() for job in jobs]
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)  # do not start the other regions
            raise

    errors = {region: problems for region, problems in zip(regions, results) if problems}
    scan.region_errors = errors
    scan.status = "partial" if errors else "succeeded"
    scan.finished_at = datetime.now(UTC)
    db.commit()
