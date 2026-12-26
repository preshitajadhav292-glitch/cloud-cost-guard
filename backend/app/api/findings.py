import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.auth import CurrentUser
from app.api.connections import ConnectionOut, list_connections
from app.cleanup.words import CLEANUPS
from app.database import Db
from app.models import AwsConnection, Cleanup, Finding, FxRate, User, UserSavings
from app.services.explain import explain
from app.services.rupees import latest_rate, to_rupees

router = APIRouter()

VISIBLE_CLEANUPS = ("approved", "running", "failed")


class CleanupState(BaseModel):
    id: uuid.UUID
    status: str
    error: str | None


class FindingOut(BaseModel):
    id: uuid.UUID
    connection_id: uuid.UUID
    title: str
    why: str
    kind: str
    resource_id: str
    resource_name: str | None
    region: str
    aws_account_id: str
    rupees_per_month: int
    is_upper_bound: bool
    status: str
    button: str | None  # None means advice only
    smaller_type: str | None
    cleanup: CleanupState | None  # one that is going on now, or that did not work


class SavingsOut(BaseModel):
    cleanups: int
    rupees_per_month: int
    rupees_so_far: int
    is_upper_bound: bool


class DashboardOut(BaseModel):
    rupees_per_month: int
    rupees_per_dollar: float
    rate_date: date
    savings: SavingsOut | None
    connections: list[ConnectionOut]
    open: list[FindingOut]
    dismissed: list[FindingOut]


def _my_findings(user: User):
    return (
        select(Finding, AwsConnection.aws_account_id)
        .join(AwsConnection, AwsConnection.id == Finding.connection_id)
        .where(AwsConnection.user_id == user.id, AwsConnection.status != "disconnected")
    )


def _newest_cleanups(db: Db, findings: list[Finding]) -> dict[uuid.UUID, Cleanup]:
    """The newest cleanup of each finding, asked in one go because a list can be long."""
    cleanups = db.scalars(
        select(Cleanup)
        .distinct(Cleanup.finding_id)
        .where(
            Cleanup.finding_id.in_([finding.id for finding in findings]),
            Cleanup.status.in_(VISIBLE_CLEANUPS),
        )
        .order_by(Cleanup.finding_id, Cleanup.created_at.desc())
    )
    return {cleanup.finding_id: cleanup for cleanup in cleanups}


def _describe(
    finding: Finding, account_id: str, rate: FxRate, cleanup: Cleanup | None
) -> FindingOut:
    words = CLEANUPS.get(finding.rule)
    return FindingOut(
        id=finding.id,
        connection_id=finding.connection_id,
        button=words.button if words else None,
        smaller_type=finding.evidence.get("smaller_type"),
        cleanup=cleanup and CleanupState(id=cleanup.id, status=cleanup.status, error=cleanup.error),
        resource_id=finding.resource_id,
        resource_name=finding.resource_name,
        region=finding.region,
        aws_account_id=account_id,
        rupees_per_month=to_rupees(finding.monthly_cost_usd, rate),
        is_upper_bound=finding.is_upper_bound,
        status=finding.status,
        **explain(finding),
    )


def _savings(db: Db, user: User, rate: FxRate) -> SavingsOut | None:
    savings = db.get(UserSavings, user.id)
    return savings and SavingsOut(
        cleanups=savings.cleanups,
        rupees_per_month=to_rupees(savings.now_usd_month, rate),
        rupees_so_far=to_rupees(savings.so_far_usd, rate),
        is_upper_bound=savings.is_upper_bound,
    )


@router.get("/dashboard")
def dashboard(user: CurrentUser, db: Db) -> DashboardOut:
    rate = latest_rate(db)
    rows = db.execute(
        _my_findings(user)
        .where(Finding.status.in_(("open", "dismissed")))
        .order_by(Finding.monthly_cost_usd.desc(), Finding.resource_id)
    ).all()
    cleanups = _newest_cleanups(db, [finding for finding, _ in rows])
    findings = [
        _describe(finding, account_id, rate, cleanups.get(finding.id))
        for finding, account_id in rows
    ]
    open_findings = [finding for finding in findings if finding.status == "open"]
    return DashboardOut(
        # Adds up the rounded amounts, so the total always matches the list on the page.
        rupees_per_month=sum(finding.rupees_per_month for finding in open_findings),
        rupees_per_dollar=rate.usd_to_inr,
        rate_date=rate.rate_date,
        savings=_savings(db, user, rate),
        connections=list_connections(user, db),
        open=open_findings,
        dismissed=[finding for finding in findings if finding.status == "dismissed"],
    )


def _set_status(
    finding_id: uuid.UUID, user: User, db: Db, old: str, new: Literal["open", "dismissed"]
) -> FindingOut:
    row = db.execute(_my_findings(user).where(Finding.id == finding_id)).first()
    if not row:
        raise HTTPException(404, "Finding not found.")
    finding, account_id = row
    if finding.status not in (old, new):
        raise HTTPException(409, "This has already been dealt with.")
    if db.scalar(
        select(Cleanup.id).where(
            Cleanup.finding_id == finding.id, Cleanup.status.in_(("approved", "running"))
        )
    ):
        raise HTTPException(409, "This is being cleaned up already.")
    finding.status = new
    db.commit()
    cleanups = _newest_cleanups(db, [finding])
    return _describe(finding, account_id, latest_rate(db), cleanups.get(finding.id))


@router.post("/findings/{finding_id}/dismiss")
def dismiss(finding_id: uuid.UUID, user: CurrentUser, db: Db) -> FindingOut:
    """The user needs this one, so stop counting it."""
    return _set_status(finding_id, user, db, old="open", new="dismissed")


@router.post("/findings/{finding_id}/reopen")
def reopen(finding_id: uuid.UUID, user: CurrentUser, db: Db) -> FindingOut:
    return _set_status(finding_id, user, db, old="dismissed", new="open")
