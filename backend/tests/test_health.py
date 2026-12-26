from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine

from app.api import health
from app.config import settings
from app.protect import MAX_BODY

LOGIN = "/api/v1/auth/login"
WRONG = {"email": "nobody@example.com", "password": "guess"}
SECRET = "only for this test, never a real one"


def test_api_is_running(client):
    assert client.get("/healthz").json() == {"status": "ok", "version": "laptop"}


def test_api_can_reach_the_database(client):
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_database_failure_is_reported_without_details(client, monkeypatch):
    nowhere = create_engine("postgresql+psycopg://user:secret@localhost:1/none")
    monkeypatch.setattr(health, "engine", nowhere)
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database is not reachable"}


def test_replies_are_protected(client):
    headers = client.get("/api/v1/me", headers={"Origin": "https://evil.example"}).headers
    assert headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff"
    assert "access-control-allow-origin" not in headers  # so other websites cannot read them
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404


def test_big_requests_are_refused(client):
    assert client.post(LOGIN, content=b"x" * (MAX_BODY + 1)).status_code == 413
    in_pieces = (b"x" * 1024 for _ in range(100))  # without saying the size first
    assert client.post(LOGIN, content=in_pieces).status_code == 413
    assert client.post(LOGIN, json=WRONG).status_code == 401


def sign(secret=SECRET, **changes) -> str:
    facts = {"iss": "netlify", "exp": datetime.now(UTC) + timedelta(minutes=1)}
    return jwt.encode(facts | changes, secret, algorithm="HS256")


@pytest.fixture
def behind_netlify(monkeypatch):
    monkeypatch.setattr(settings, "netlify_proxy_secret", SecretStr(SECRET))


@pytest.mark.parametrize(
    "signature",
    [
        "",
        "nonsense",
        sign("another secret that is long enough"),
        sign(iss="someone else"),
        sign(exp=datetime(2026, 1, 1, tzinfo=UTC)),
        jwt.encode({"iss": "netlify", "exp": 9999999999}, None, algorithm="none"),
    ],
)
def test_only_netlify_gets_in(client, behind_netlify, signature):
    assert client.post(LOGIN, json=WRONG, headers={"x-nf-sign": signature}).status_code == 403
    assert client.get("/healthz").status_code == 200  # Kubernetes asks from inside


def test_visitors_are_counted_apart(client, behind_netlify):
    def log_in(address):
        headers = {"x-nf-sign": sign(), "x-nf-client-connection-ip": address}
        return client.post(LOGIN, json=WRONG, headers=headers).status_code

    assert [log_in("203.0.113.1") for _ in range(6)] == [401] * 5 + [429]
    assert log_in("203.0.113.2") == 401


def test_odd_input_gives_no_server_error(log_in):
    riya = log_in()
    assert riya.get(f"/api/v1/audit-log?before={9**30}").status_code == 422
    odd = {"token": "x", "full_name": "Ri\0ya", "password": "three random words"}
    assert riya.post("/api/v1/auth/verify-email", json=odd).status_code == 422


def test_request_log_has_no_visitor_and_no_id(client, caplog):
    caplog.set_level("INFO", logger="request")
    client.get("/api/v1/connections/5b0f7d2e-0000-4000-8000-000000000000?email=riya@example.com")
    client.get("/api/v1/nothing-here")
    client.get("/healthz")
    first, second = [record.getMessage() for record in caplog.records if record.name == "request"]
    assert first.startswith("method=GET route=/connections/{connection_id} status=401 ms=")
    assert second.startswith("method=GET route=none status=404 ms=")
