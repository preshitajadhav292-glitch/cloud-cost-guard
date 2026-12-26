import re
import smtplib
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.database import new_session
from app.models import Alert, AlertFinding, AwsConnection, Finding, Scan, User
from app.scanner.queue import queue_daily_scans
from app.services import emails, india
from app.services.alerts import MAX_ATTEMPTS, prepare_alert, send_next_alert
from app.services.rupees import format_rupees
from app.workers.scan import do_next_jobs

API = "/api/v1"


@pytest.fixture
def db():
    with new_session() as db:
        yield db


@pytest.fixture
def riya(db):
    user = User(full_name="Riya", email="riya@example.com", password_hash="x")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def account(db, riya):
    return add_account(db, riya, "111111111111")


def add_account(db, user, number):
    connection = AwsConnection(
        user_id=user.id,
        external_id=f"ccg-{number}",
        scan_role_arn=f"arn:aws:iam::{number}:role/CloudCostGuardScan",
        aws_account_id=number,
        status="active",
    )
    db.add(connection)
    db.commit()
    return connection


def add_disk(db, account, name, usd=10):
    disk = Finding(
        connection_id=account.id,
        rule="unattached_ebs",
        region="ap-south-1",
        resource_id=f"vol-{name}",
        resource_name=name,
        monthly_cost_usd=usd,
        evidence={"volume_type": "gp3", "size_gb": 100},
    )
    db.add(disk)
    db.commit()
    return disk


def next_day(monkeypatch, days=1):
    later = india.now() + timedelta(days=days)
    monkeypatch.setattr(india, "now", lambda: later)


def test_one_email_a_day_with_only_new_waste(db, riya, account, outbox, monkeypatch):
    prepare_alert(db, riya.id)
    assert not send_next_alert(db)  # no waste, no email

    add_disk(db, account, "first-disk")
    prepare_alert(db, riya.id)
    assert send_next_alert(db) and not send_next_alert(db)
    [(to, subject, body)] = outbox
    assert to == "riya@example.com"
    assert subject == "New AWS waste: up to ₹929 a month"  # 10 dollars at 92.89
    assert "first-disk" in body

    add_disk(db, account, "second-disk")
    prepare_alert(db, riya.id)
    assert not send_next_alert(db)  # one was sent today already

    next_day(monkeypatch)
    prepare_alert(db, riya.id)
    assert send_next_alert(db)
    assert "second-disk" in outbox[1][2] and "first-disk" not in outbox[1][2]

    next_day(monkeypatch)
    prepare_alert(db, riya.id)
    assert not send_next_alert(db)


def test_sample_data_is_marked(db, riya, account, outbox, monkeypatch):
    monkeypatch.setattr(settings, "sample_data", True)
    add_disk(db, account, "first-disk")
    prepare_alert(db, riya.id)
    send_next_alert(db)
    [(_, subject, body)] = outbox
    assert subject.startswith("[Sample data]") and "pretend AWS account" in body


def test_waste_marked_as_needed_is_not_emailed(db, riya, account, outbox):
    add_disk(db, account, "needed").status = "dismissed"
    db.commit()
    prepare_alert(db, riya.id)
    assert not send_next_alert(db)


def test_two_accounts_share_one_email(db, riya, account, outbox):
    other = add_account(db, riya, "222222222222")
    add_disk(db, account, "disk-one")
    scan = Scan(connection_id=other.id, trigger="daily")
    db.add(scan)
    db.commit()
    prepare_alert(db, riya.id)
    assert not send_next_alert(db)  # the other account is still waiting for its scan

    add_disk(db, other, "disk-two")
    scan.status = "succeeded"
    db.commit()
    prepare_alert(db, riya.id)
    assert send_next_alert(db)
    assert len(outbox) == 1 and "disk-one" in outbox[0][2] and "disk-two" in outbox[0][2]


def test_failed_email_is_tried_again_and_then_moves_to_tomorrow(
    db, riya, account, monkeypatch, outbox
):
    def broken(*_, **__):
        raise smtplib.SMTPServerDisconnected("no mail server")

    add_disk(db, account, "disk")
    prepare_alert(db, riya.id)
    working = emails.deliver
    monkeypatch.setattr(emails, "deliver", broken)
    for _ in range(MAX_ATTEMPTS):
        assert send_next_alert(db)
        assert not send_next_alert(db)  # waits a few minutes before trying again
        db.execute(update(Alert).values(next_try_at=datetime.now(UTC)))
        db.commit()
    assert send_next_alert(db)
    assert db.scalar(select(Alert.status)) == "failed"
    assert db.scalar(select(AlertFinding.finding_id)) is None

    monkeypatch.setattr(emails, "deliver", working)
    next_day(monkeypatch)
    prepare_alert(db, riya.id)
    assert send_next_alert(db) and len(outbox) == 1


def test_alert_waits_when_the_day_is_full(db, riya, account, monkeypatch, outbox):
    add_disk(db, account, "disk")
    prepare_alert(db, riya.id)
    monkeypatch.setattr("app.services.alerts.book_email", lambda *_: False)
    for _ in range(MAX_ATTEMPTS + 2):  # waiting never counts as a failed try
        assert send_next_alert(db)
        assert not send_next_alert(db)
        db.execute(update(Alert).values(next_try_at=datetime.now(UTC)))
        db.commit()
    assert db.scalar(select(Alert.status)) == "pending" and outbox == []


def test_nothing_is_sent_if_it_was_dealt_with_or_switched_off(db, riya, account, outbox):
    disk = add_disk(db, account, "disk")
    prepare_alert(db, riya.id)
    disk.status, disk.closed_at = "resolved", datetime.now(UTC)
    db.commit()
    assert send_next_alert(db)

    add_disk(db, account, "another")
    prepare_alert(db, riya.id)
    riya.alerts_enabled = False
    db.commit()
    assert send_next_alert(db)
    prepare_alert(db, riya.id)
    assert not send_next_alert(db)
    assert outbox == []


def test_long_lists_are_cut(db, riya, account, outbox):
    for number in range(12):
        add_disk(db, account, f"disk-{number}")
    prepare_alert(db, riya.id)
    send_next_alert(db)
    assert outbox[0][2].count("A disk attached to nothing") == 10
    assert "And 2 more" in outbox[0][2]


def test_unsubscribe_link_works_without_login(db, riya, account, outbox, client):
    add_disk(db, account, "disk")
    prepare_alert(db, riya.id)
    send_next_alert(db)
    token = re.search(r"/unsubscribe#token=(\S+)", outbox[0][2]).group(1)

    wrong = {"token": "00000000-0000-4000-8000-000000000000"}
    assert client.post(f"{API}/alerts/unsubscribe", json=wrong).status_code == 400
    assert client.post(f"{API}/alerts/unsubscribe", json={"token": token}).status_code == 200
    db.refresh(riya)
    assert riya.alerts_enabled is False


def test_switch_on_the_dashboard(log_in, client):
    riya = log_in()
    assert riya.get(f"{API}/me").json()["alerts_enabled"] is True
    changed = riya.patch(f"{API}/me", json={"alerts_enabled": False, "role": "admin"}).json()
    assert changed["alerts_enabled"] is False and changed["role"] == "user"
    assert riya.get(f"{API}/me").json()["alerts_enabled"] is False
    assert client.patch(f"{API}/me", json={"alerts_enabled": False}).status_code == 401


@pytest.mark.parametrize(
    ("clock", "expected_day"),
    [((25, 1, 59), 24), ((25, 2, 0), 25), ((25, 23, 0), 25)],
)
def test_day_starts_with_the_two_am_scan(monkeypatch, clock, expected_day):
    day, hour, minute = clock
    current = datetime(2026, 12, day, hour, minute, tzinfo=india.INDIA)
    monkeypatch.setattr(india, "now", lambda: current)
    assert india.last_daily_scan_time() == datetime(
        2026, 12, expected_day, 2, 0, tzinfo=india.INDIA
    )
    assert india.today() == date(2026, 12, 25)


def test_daily_scan_is_queued_once(db, account, monkeypatch):
    assert queue_daily_scans(db) == 1
    db.execute(update(Scan).values(status="succeeded"))
    db.commit()
    assert queue_daily_scans(db) == 0
    next_day(monkeypatch)
    assert queue_daily_scans(db) == 1


def test_from_scan_to_email(aws, log_in, outbox):
    riya = log_in()
    connection = riya.post(f"{API}/connections").json()["id"]
    account = {"account_number": "123456789012"}
    riya.post(f"{API}/connections/{connection}/verify", json=account)
    assert do_next_jobs() and not do_next_jobs()
    [(_, subject, body)] = outbox
    assert subject == "New AWS waste: up to ₹5,169 a month"
    assert body.count("\n* ") == 5 and "up to ₹186" in body


@pytest.mark.parametrize(
    ("amount", "text"),
    [(0, "₹0"), (999, "₹999"), (5169, "₹5,169"), (123456, "₹1,23,456"), (12345678, "₹1,23,45,678")],
)
def test_indian_commas(amount, text):
    assert format_rupees(amount) == text
