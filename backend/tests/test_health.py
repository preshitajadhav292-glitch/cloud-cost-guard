from sqlalchemy import create_engine

from app.api import health
from app.config import settings


def test_api_is_running(client):
    assert client.get("/healthz").json() == {"status": "ok"}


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


def test_only_our_website_may_read_replies(client):
    ours = client.get("/healthz", headers={"Origin": settings.frontend_origin})
    other = client.get("/healthz", headers={"Origin": "https://evil.example"})
    assert ours.headers["access-control-allow-origin"] == settings.frontend_origin
    assert "access-control-allow-origin" not in other.headers
