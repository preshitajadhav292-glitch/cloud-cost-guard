import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.auth import CurrentUser
from app.api.connections import ConnectionOut, list_connections
from app.database import Db
from app.models import AwsConnection, Finding, FxRate, User
from app.services.explain import explain
from app.services.rupees import latest_rate, to_rupees

router = APIRouter()


class FindingOut(BaseModel):
    id: uuid.UUID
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


class DashboardOut(BaseModel):
    rupees_per_month: int
    rupees_per_dollar: float
    rate_date: date
    connections: list[ConnectionOut]
    open: list[FindingOut]
    dismissed: list[FindingOut]


def _my_findings(user: User):
    return (
        select(Finding, AwsConnection.aws_account_id)
        .join(AwsConnection, AwsConnection.id == Finding.connection_id)
        .where(AwsConnection.user_id == user.id, AwsConnection.status != "disconnected")
    )


def _describe(finding: Finding, account_id: str, rate: FxRate) -> FindingOut:
    return FindingOut(
        id=finding.id,
        resource_id=finding.resource_id,
        resource_name=finding.resource_name,
        region=finding.region,
        aws_account_id=account_id,
        rupees_per_month=to_rupees(finding.monthly_cost_usd, rate),
        is_upper_bound=finding.is_upper_bound,
        status=finding.status,
        **explain(finding),
    )


@router.get("/dashboard")
def dashboard(user: CurrentUser, db: Db) -> DashboardOut:
    rate = latest_rate(db)
    rows = db.execute(
        _my_findings(user)
        .where(Finding.status.in_(("open", "dismissed")))
        .order_by(Finding.monthly_cost_usd.desc(), Finding.resource_id)
    ).all()
    findings = [_describe(finding, account_id, rate) for finding, account_id in rows]
    open_findings = [finding for finding in findings if finding.status == "open"]
    return DashboardOut(
        # Adds up the rounded amounts, so the total always matches the list on the page.
        rupees_per_month=sum(finding.rupees_per_month for finding in open_findings),
        rupees_per_dollar=rate.usd_to_inr,
        rate_date=rate.rate_date,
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
    finding.status = new
    db.commit()
    return _describe(finding, account_id, latest_rate(db))


@router.post("/findings/{finding_id}/dismiss")
def dismiss(finding_id: uuid.UUID, user: CurrentUser, db: Db) -> FindingOut:
    """The user needs this one, so stop counting it."""
    return _set_status(finding_id, user, db, old="open", new="dismissed")


@router.post("/findings/{finding_id}/reopen")
def reopen(finding_id: uuid.UUID, user: CurrentUser, db: Db) -> FindingOut:
    return _set_status(finding_id, user, db, old="dismissed", new="open")
