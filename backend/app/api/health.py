import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/healthz")
def healthz() -> dict[str, str]:
    """Is the API running? Kubernetes restarts it if this stops answering."""
    return {"status": "ok"}


@router.get("/readyz")
def readyz() -> dict[str, str]:
    """Can the API reach the database? Kubernetes sends no visitors until it can."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        log.exception("Database check failed")
        raise HTTPException(status_code=503, detail="Database is not reachable") from None
    return {"status": "ready", "database": "ok"}
