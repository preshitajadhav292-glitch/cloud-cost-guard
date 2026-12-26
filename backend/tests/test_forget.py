from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update

from app.database import new_session
from app.models import AuditEntry, AwsConnection, Cleanup, EmailToken, Finding, User
from app.scanner import queue
from app.services import tokens
from app.services.forget import tidy_up
from app.workers.scan import work_once
from tests.test_cleanup import PASSWORD, prepare, riya  # noqa: F401

API = "/api/v1"


def everything(owner) -> str:
    """The whole database as text, so nothing can hide in a table we forgot."""
    with owner.connect() as connection:
        tables = connection.scalars(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).all()
        return "\n".join(
            f"{table}: {row}"
            for table in tables
            for row in connection.scalars(text(f'SELECT t::text FROM "{table}" t'))
        )


def test_account_and_data_are_deleted(riya, client, outbox, owner):  # noqa: F811
    prepare(riya, "old-project-data")
    client.post(f"{API}/auth/forgot-password", json={"email": "RIYA@example.com"})
    before = everything(owner)
    assert "riya@example.com" in before.lower() and "old-project-data" in before

    assert riya.post(f"{API}/me/delete", json={"password": "a wrong guess"}).status_code == 403
    assert riya.get(f"{API}/me").status_code == 200
    assert riya.post(f"{API}/me/delete", json=PASSWORD).status_code == 200

    after = everything(owner)
    assert "riya" not in after.lower()
    kept = {line.split(":")[0] for line in after.splitlines()}
    assert kept <= {
        "audit_log",
        "alembic_version",
        "fx_rates",
        "price_cache",
        "email_hours",
        "attempts",
    }
    assert riya.get(f"{API}/me").status_code == 401
    assert "deleted" in outbox[-1][1] and outbox[-1][0] == "riya@example.com"
    with new_session() as db:
        last = db.scalar(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(1))
        assert last.event == "user.deleted"


def test_only_my_own_account_is_deleted(riya, log_in):  # noqa: F811
    aman = log_in("aman@example.com")
    assert aman.post(f"{API}/me/delete", json=PASSWORD).status_code == 200
    assert len(riya.get(f"{API}/dashboard").json()["open"]) == 5


def test_a_cleanup_is_finished_first(riya):  # noqa: F811
    cleanup = prepare(riya, "old-project-data")["id"]
    riya.post(f"{API}/cleanups/{cleanup}/approve", json=PASSWORD)
    assert riya.post(f"{API}/me/delete", json=PASSWORD).status_code == 409
    with new_session() as db:
        assert db.scalar(select(func.count()).select_from(Cleanup)) == 1
        assert db.scalar(select(func.count()).select_from(Finding)) == 5


def test_deleting_during_a_scan(riya, monkeypatch):  # noqa: F811
    with new_session() as db:
        queue.queue_scan(db, db.scalar(select(AwsConnection)), "manual")
        db.commit()

    def delete_now(_):
        assert riya.post(f"{API}/me/delete", json=PASSWORD).status_code == 200

    monkeypatch.setattr("app.scanner.run.refresh_rate", delete_now)
    assert work_once()  # the worker carries on with the next job


def test_old_rows_are_cleared(client, log_in, outbox):
    log_in()
    for email in ("old@example.com", "waiting@example.com"):
        client.post(f"{API}/auth/signup", json={"email": email})
    long_ago = datetime.now(UTC) - timedelta(days=8)
    with new_session() as db:
        db.execute(update(User).values(created_at=long_ago))
        db.execute(text("UPDATE attempts SET at = now() - interval '1 hour'"))
        db.execute(text("UPDATE sessions SET expires_at = now()"))
        db.execute(update(EmailToken).values(expires_at=long_ago))
        waiting = db.scalar(select(User).where(User.email == "waiting@example.com"))
        tokens.create_email_token(db, waiting.id, "verify_email")
        db.commit()
        tidy_up(db)
        emails = set(db.scalars(select(User.email)))
        assert emails == {"riya@example.com", "waiting@example.com"}
        for table, left in (("attempts", 0), ("sessions", 0), ("email_tokens", 1)):
            assert db.scalar(text(f"SELECT count(*) FROM {table}")) == left
