import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql

# Tests wipe their data, so they always use their own database, never the one you develop with.
# This has to happen before anything imports the app.
MAIN_DB = os.environ["DB_NAME"]
TEST_DB = os.environ["DB_NAME"] = f"{MAIN_DB}_test"
os.environ.update(
    SMTP_HOST="email.invalid",
    EMAIL_FROM="test@example.com",
    COOKIE_SECURE="true",
    SCANNER_PRINCIPAL_ARN="arn:aws:iam::123456789012:user/scanner",
)

from fastapi.testclient import TestClient

from app.database import engine
from app.main import app
from app.services import emails


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        dbname=MAIN_DB,
        autocommit=True,
    ) as connection:
        name = sql.Identifier(TEST_DB)
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(name))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def empty_tables():
    with engine.begin() as connection:
        connection.exec_driver_sql("TRUNCATE users, attempts CASCADE")


@pytest.fixture
def new_client():
    # https, because the login cookie is only sent over a secure connection
    return lambda: TestClient(app, base_url="https://api.test")


@pytest.fixture
def client(new_client):
    return new_client()


@pytest.fixture
def outbox(monkeypatch):
    """Collects emails instead of sending them."""
    sent = []
    monkeypatch.setattr(emails, "send_email", lambda *message: sent.append(message))
    return sent
