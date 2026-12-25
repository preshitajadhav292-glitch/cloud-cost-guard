"""One scan of one AWS account, from borrowing the role to saving what was found."""

import logging
from datetime import UTC, datetime

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.aws.access import (
    AWS_CONFIG,
    HOME_REGION,
    RoleProblem,
    check_role_needs_external_id,
    open_scan_session,
)
from app.models import AwsConnection, Finding, Scan
from app.scanner.prices import get_price
from app.scanner.rules import CHECKS, PriceMissing, Waste
from app.services.rupees import refresh_rate

log = logging.getLogger(__name__)

LIVE = Finding.status.in_(("open", "dismissed"))


def _save(db: Session, connection: AwsConnection, region: str, found: list[Waste]) -> None:
    """Add new waste. Waste we already know about is updated, not added again."""
    for waste in found:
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
                index_where=LIVE,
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


def _scan_region(db: Session, connection: AwsConnection, session, region: str) -> list[str]:
    ec2 = session.client("ec2", region_name=region, config=AWS_CONFIG)
    cloudwatch = session.client("cloudwatch", region_name=region, config=AWS_CONFIG)
    problems = []
    for check, rules in CHECKS:
        try:
            found = list(
                check(ec2, cloudwatch, lambda item: get_price(db, region, item), datetime.now(UTC))
            )
        except (ClientError, BotoCoreError, PriceMissing) as error:
            log.warning("%s failed in %s: %s", check.__name__, region, error)
            problems.append(f"{check.__name__}: {type(error).__name__}")
            continue
        _save(db, connection, region, found)
        for rule in rules:
            still_there = {waste.resource_id for waste in found if waste.rule == rule}
            _close_gone(db, connection, region, rule, still_there)
        db.commit()
    return problems


def _regions(session) -> list[str]:
    ec2 = session.client("ec2", region_name=HOME_REGION, config=AWS_CONFIG)
    return [region["RegionName"] for region in ec2.describe_regions()["Regions"]]


def run_scan(db: Session, scan: Scan) -> None:
    connection = db.get(AwsConnection, scan.connection_id)
    try:
        session = open_scan_session(connection)
        if connection.status != "active":
            check_role_needs_external_id(connection)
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
    connection.status = "active"
    connection.last_error = None
    db.commit()

    refresh_rate(db)
    errors = {}
    for region in _regions(session):
        if problems := _scan_region(db, connection, session, region):
            errors[region] = problems

    scan.region_errors = errors
    scan.status = "partial" if errors else "succeeded"
    scan.finished_at = datetime.now(UTC)
    db.commit()
