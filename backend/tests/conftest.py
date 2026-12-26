import base64
import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from psycopg import sql
from sqlalchemy import create_engine


def new_key() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    secret = key.private_bytes(Encoding.DER, PrivateFormat.PKCS8, NoEncryption())
    return base64.b64encode(secret).decode()


# Tests wipe their data, so they always use their own database, never the one you develop with.
# This has to happen before anything imports the app.
MAIN_DB = os.environ["DB_NAME"]
TEST_DB = os.environ["DB_NAME"] = f"{MAIN_DB}_test"
os.environ.update(
    SMTP_HOST="email.invalid",
    EMAIL_FROM="test@example.com",
    COOKIE_SECURE="true",
    NETLIFY_PROXY_SECRET="",
    API_DOCS="false",
    SAMPLE_DATA="false",
    AWS_ISSUER="https://ccg.test/aws",
    SCAN_KEY=new_key(),
    CLEANUP_KEY=new_key(),
    CLEANUP_AVAILABLE="true",
)

from datetime import UTC, datetime

import boto3
from fastapi.testclient import TestClient
from moto import mock_aws
from moto.sts.responses import TokenResponse

from app.database import engine, new_session
from app.main import app
from app.models import User
from app.scanner import run
from app.services import emails, passwords
from dev import fake_aws

API = "/api/v1"


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ["DB_OWNER"],
        password=os.environ["DB_OWNER_PASSWORD"],
        dbname=MAIN_DB,
        autocommit=True,
    ) as connection:
        name = sql.Identifier(TEST_DB)
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(name))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(scope="session")
def owner(database):
    """The login that owns the tables. The app itself uses the smaller one."""
    return create_engine(
        engine.url.set(username=os.environ["DB_OWNER"], password=os.environ["DB_OWNER_PASSWORD"])
    )


@pytest.fixture(autouse=True)
def empty_tables(owner):
    with owner.begin() as connection:
        connection.exec_driver_sql("TRUNCATE users, attempts, email_hours CASCADE")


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
    monkeypatch.setattr(emails, "deliver", lambda *message, **_: sent.append(message))
    return sent


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setattr(
        run, "_regions", lambda _: [fake_aws.MUMBAI]
    )  # one region keeps the tests quick
    monkeypatch.setattr(run, "refresh_rate", lambda _: None)
    # Put back after each test.
    original = TokenResponse.assume_role_with_web_identity
    monkeypatch.setattr(TokenResponse, "assume_role_with_web_identity", original)
    with mock_aws():
        fake_aws.check_codes()
        fake_aws.add_sample_waste({})
        fake_aws.add_prices()
        yield boto3.client("ec2", region_name=fake_aws.MUMBAI)


@pytest.fixture
def log_in(new_client):
    """Logs in a new person by writing the login straight into the database."""

    def log_in(email="riya@example.com"):
        with new_session() as db:
            db.add(
                User(
                    full_name="Riya",
                    email=email,
                    password_hash=passwords.hash_password("three random words"),
                    email_verified_at=datetime.now(UTC),
                )
            )
            db.commit()
        client = new_client()
        details = {"email": email, "password": "three random words"}
        assert client.post(f"{API}/auth/login", json=details).status_code == 200
        return client

    return log_in
