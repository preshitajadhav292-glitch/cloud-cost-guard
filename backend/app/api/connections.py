import re
import secrets
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import CurrentUser
from app.aws.access import cleanup_role_template, scan_role_command, scan_role_template
from app.config import settings
from app.database import Db
from app.models import AwsConnection, Finding, Scan
from app.scanner.queue import ACTIVE, do_not_wait, queue_scan
from app.services import audit

router = APIRouter()

ACCOUNT_NUMBER = re.compile(r"\d{12}", re.ASCII)
# Our own identity may only borrow roles whose name starts this way, so other roles cannot work.
CLEANUP_ROLE_ARN = re.compile(r"arn:aws:iam::(\d{12}):role/CloudCostGuardCleanup", re.ASCII)


class AccountIn(BaseModel):
    account_number: Annotated[str, StringConstraints(max_length=50)]


class RoleIn(BaseModel):
    role_arn: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class ScanOut(BaseModel):
    status: str
    queued_at: datetime
    finished_at: datetime | None
    has_errors: bool


class ConnectionOut(BaseModel):
    id: uuid.UUID
    aws_account_id: str | None
    external_id: str
    setup_command: str | None  # only until the account is connected
    status: str
    last_error: str | None
    last_scan: ScanOut | None
    cleanup_available: bool
    cleanup_external_id: str
    cleanup_status: str
    cleanup_error: str | None


def describe(db: Session, connection: AwsConnection) -> ConnectionOut:
    scan = db.scalar(
        select(Scan)
        .where(Scan.connection_id == connection.id)
        .order_by(Scan.queued_at.desc())
        .limit(1)
    )
    return ConnectionOut(
        id=connection.id,
        aws_account_id=connection.aws_account_id,
        external_id=connection.external_id,
        setup_command=None if connection.status == "active" else scan_role_command(connection),
        status=connection.status,
        last_error=connection.last_error,
        last_scan=scan
        and ScanOut(
            status=scan.status,
            queued_at=scan.queued_at,
            finished_at=scan.finished_at,
            has_errors=bool(scan.region_errors),
        ),
        cleanup_available=bool(settings.cleanup_principal_arn),
        cleanup_external_id=connection.cleanup_external_id,
        cleanup_status=connection.cleanup_status,
        cleanup_error=connection.cleanup_error,
    )


def _my_connections(user: CurrentUser):
    return select(AwsConnection).where(
        AwsConnection.user_id == user.id, AwsConnection.status != "disconnected"
    )


def get_my_connection(connection_id: uuid.UUID, user: CurrentUser, db: Db) -> AwsConnection:
    """Someone else's account gives 404, the same as one that does not exist."""
    connection = db.scalar(_my_connections(user).where(AwsConnection.id == connection_id))
    if not connection:
        raise HTTPException(404, "AWS account not found.")
    return connection


MyConnection = Annotated[AwsConnection, Depends(get_my_connection)]


@router.post("/connections", status_code=201)
def start_connection(user: CurrentUser, db: Db) -> ConnectionOut:
    """Start connecting an account. An unfinished one is continued instead of starting again."""
    db.refresh(user, with_for_update=True)  # two clicks at once must not start two connections
    unfinished = _my_connections(user).where(AwsConnection.status != "active")
    connection = db.scalar(unfinished.limit(1))
    if not connection:
        connection = AwsConnection(user_id=user.id, external_id=f"ccg-{secrets.token_hex(16)}")
        db.add(connection)
        db.commit()
    return describe(db, connection)


@router.get("/connections")
def list_connections(user: CurrentUser, db: Db) -> list[ConnectionOut]:
    connections = db.scalars(_my_connections(user).order_by(AwsConnection.created_at)).all()
    return [describe(db, connection) for connection in connections]


@router.get("/connections/{connection_id}")
def get_connection(connection: MyConnection, db: Db) -> ConnectionOut:
    return describe(db, connection)


@router.get("/connections/{connection_id}/template")
def download_template(connection: MyConnection) -> Response:
    return Response(
        scan_role_template(connection),
        media_type="application/yaml",
        headers={"Content-Disposition": 'attachment; filename="scan-role.yaml"'},
    )


@router.get("/connections/{connection_id}/cleanup-template")
def download_cleanup_template(connection: MyConnection) -> Response:
    if not settings.cleanup_principal_arn:
        raise HTTPException(409, "Cleanup is not available here yet.")
    return Response(
        cleanup_role_template(connection),
        media_type="application/yaml",
        headers={"Content-Disposition": 'attachment; filename="cleanup-role.yaml"'},
    )


@router.post("/connections/{connection_id}/verify", status_code=202)
def verify_connection(body: AccountIn, connection: MyConnection, db: Db) -> ConnectionOut:
    """Save the account. The worker then tests its role and scans, as the API holds no AWS keys."""
    account = re.sub(r"[\s-]", "", body.account_number)  # AWS shows it as 1234-5678-9012
    if not ACCOUNT_NUMBER.fullmatch(account):
        raise HTTPException(400, "An AWS account number has 12 digits. Please check it.")
    if connection.status == "active" or db.scalar(
        select(Scan.id).where(Scan.connection_id == connection.id, ACTIVE)
    ):
        raise HTTPException(409, "This role is already connected or still being checked.")
    if connection.aws_account_id != account and db.scalar(
        select(Finding.id).where(Finding.connection_id == connection.id).limit(1)
    ):
        raise HTTPException(409, "That is a different AWS account. Connect it separately.")
    connection.scan_role_arn = f"arn:aws:iam::{account}:role/CloudCostGuardScan"
    connection.aws_account_id = account
    connection.status = "pending"
    connection.last_error = None
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You have already connected this AWS account.") from None
    queue_scan(db, connection, "first")
    db.commit()
    return describe(db, connection)


@router.post("/connections/{connection_id}/scans", status_code=202)
def scan_now(connection: MyConnection, db: Db) -> ConnectionOut:
    if connection.status != "active":
        raise HTTPException(409, "Connect this AWS account first.")
    do_not_wait(db, connection)
    queue_scan(db, connection, "manual")
    db.commit()
    return describe(db, connection)


@router.delete("/connections/{connection_id}", status_code=204)
def disconnect(connection: MyConnection, user: CurrentUser, db: Db) -> None:
    if connection.status == "active":
        audit.record(
            db,
            user.id,
            "user",
            "account.disconnected",
            connection.id,
            account=connection.aws_account_id,
        )
    connection.status = "disconnected"
    db.commit()
