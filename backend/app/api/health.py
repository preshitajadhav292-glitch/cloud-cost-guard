import logging
import os

from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine

log = logging.getLogger(__name__)
router = APIRouter()

VERSION = os.environ.get("APP_VERSION", "laptop")  # Jenkins puts the commit here


@router.get("/healthz")
def healthz() -> dict[str, str]:
    """Is the API running, and which version? Our host restarts it if this stops answering."""
    return {"status": "ok", "version": VERSION}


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
