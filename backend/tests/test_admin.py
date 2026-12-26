from datetime import timedelta

import pytest
from sqlalchemy import update

from app.database import new_session
from app.models import Cleanup, User
from app.workers import cleanup as cleanup_worker
from app.workers import scan as scan_worker
from tests.test_cleanup import ACCOUNT, approve, riya, waste  # noqa: F401

API = "/api/v1"
TOTALS = f"{API}/admin/totals"
NOTHING = {
    "users": 0,
    "waste_rupees_per_month": 0,
    "waste_is_upper_bound": False,
    "saved_rupees_so_far": 0,
    "saving_rupees_per_month": 0,
    "saving_is_upper_bound": False,
    "cleanups": 0,
}


def change_user(email, **values):
    with new_session() as db:
        db.execute(update(User).where(User.email == email).values(**values))
        db.commit()


@pytest.fixture
def admin(log_in):
    """Set up the way the README says: an admin's own account is left out of the totals."""
    client = log_in("admin@example.com")
    change_user("admin@example.com", role="admin", is_internal=True)
    return client


def test_only_admins_get_in(client, log_in):
    assert client.get(TOTALS).status_code == 401
    aman = log_in("aman@example.com")
    assert aman.get(TOTALS).status_code == 403
    aman.patch(f"{API}/me", json={"alerts_enabled": True, "role": "admin"})
    assert aman.get(TOTALS).status_code == 403


def test_everything_is_zero_before_the_first_user(admin, outbox):
    admin.post(f"{API}/auth/signup", json={"email": "unfinished@example.com"})
    assert admin.get(TOTALS).json() == NOTHING


def test_waste_is_the_same_as_on_the_dashboard(admin, riya):  # noqa: F811
    totals = admin.get(TOTALS).json()
    dashboard = riya.get(f"{API}/dashboard").json()
    assert totals["users"] == 1
    # The dashboard rounds each item first, so the two can differ by a few rupees.
    assert totals["waste_rupees_per_month"] == pytest.approx(dashboard["rupees_per_month"], abs=3)
    assert totals["waste_is_upper_bound"]

    disk = waste(riya)["old-project-data"]
    riya.post(f"{API}/findings/{disk['id']}/dismiss")
    without_disk = admin.get(TOTALS).json()["waste_rupees_per_month"]
    assert totals["waste_rupees_per_month"] - without_disk == pytest.approx(
        disk["rupees_per_month"], abs=1
    )


def test_connecting_again_does_not_count_twice(admin, riya, log_in):  # noqa: F811
    before = admin.get(TOTALS).json()
    riya.delete(riya.connection)
    assert admin.get(TOTALS).json() == before  # it was found, so it still counts

    aman = log_in("aman@example.com")  # two people can look after one AWS account
    for person in (riya, aman):
        connection = person.post(f"{API}/connections").json()["id"]
        person.post(f"{API}/connections/{connection}/verify", json={"account_number": ACCOUNT})
        assert scan_worker.work_once()
        assert len(person.get(f"{API}/dashboard").json()["open"]) == 5
    assert admin.get(TOTALS).json() == before | {"users": 2}


def test_savings_come_from_finished_cleanups(admin, riya):  # noqa: F811
    found = admin.get(TOTALS).json()["waste_rupees_per_month"]
    server = waste(riya)["hackathon-server"]["rupees_per_month"]
    approve(riya, "hackathon-server")
    assert admin.get(TOTALS).json()["cleanups"] == 0  # approved, but not done yet
    assert cleanup_worker.work_once()
    with new_session() as db:
        db.execute(update(Cleanup).values(finished_at=Cleanup.finished_at - timedelta(days=30)))
        db.commit()

    totals = admin.get(TOTALS).json()
    assert totals["cleanups"] == 1
    assert totals["saving_rupees_per_month"] == server
    assert totals["saved_rupees_so_far"] == server  # one month has passed
    assert totals["waste_rupees_per_month"] == found  # cleaned up waste was still found


def test_our_own_accounts_are_left_out(admin, riya):  # noqa: F811
    approve(riya, "hackathon-server")
    assert cleanup_worker.work_once()
    change_user("riya@example.com", is_internal=True)
    assert admin.get(TOTALS).json() == NOTHING
