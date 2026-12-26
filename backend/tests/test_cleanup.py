import json
from datetime import UTC, datetime, timedelta

import pytest
from botocore.exceptions import ClientError
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.aws import access
from app.cleanup import actions, run
from app.config import settings
from app.database import new_session
from app.models import AwsConnection, Cleanup, Finding
from app.scanner.rules import Waste
from app.scanner.run import _save
from app.workers import cleanup as cleanup_worker
from app.workers import scan as scan_worker
from dev import fake_aws

API = "/api/v1"
ACCOUNT = fake_aws.ACCOUNT
SCAN_ROLE = f"arn:aws:iam::{ACCOUNT}:role/CloudCostGuardScan"
CLEANUP_ROLE = f"arn:aws:iam::{ACCOUNT}:role/CloudCostGuardCleanup"
NOW = datetime(2026, 12, 25, 10, tzinfo=UTC)
PASSWORD = {"password": "three random words"}


@pytest.fixture
def riya(aws, log_in):
    """Riya has connected her account and switched cleanup on. The first scan is done."""
    client = log_in()
    connection = client.post(f"{API}/connections").json()["id"]
    client.connection = f"{API}/connections/{connection}"
    client.post(f"{client.connection}/verify", json={"account_number": ACCOUNT})
    scan_worker.work_once()
    client.put(f"{client.connection}/cleanup-role", json={"role_arn": CLEANUP_ROLE})
    assert cleanup_worker.work_once()
    assert client.get(client.connection).json()["cleanup_status"] == "active"
    return client


def waste(client) -> dict[str, dict]:
    return {f["resource_name"]: f for f in client.get(f"{API}/dashboard").json()["open"]}


def prepare(client, name) -> dict:
    response = client.post(f"{API}/findings/{waste(client)[name]['id']}/cleanup")
    assert response.status_code == 201, response.text
    return response.json()


def approve(client, name) -> str:
    cleanup = prepare(client, name)
    response = client.post(f"{API}/cleanups/{cleanup['id']}/approve", json=PASSWORD)
    assert response.status_code == 202, response.text
    return f"{API}/cleanups/{cleanup['id']}"


def history(client) -> list[str]:
    return [entry["what"] for entry in client.get(f"{API}/audit-log").json()]


def test_nothing_happens_before_approval(riya, aws):
    request = prepare(riya, "old-project-data")
    assert request["ask"] == "Delete disk" and request["can_undo"] is False
    assert request["rupees_per_month"] == 847
    assert prepare(riya, "old-project-data")["id"] == request["id"]  # opening it twice is harmless
    assert not cleanup_worker.work_once()
    assert aws.describe_volumes(VolumeIds=[request["resource_id"]])["Volumes"]

    assert riya.post(f"{API}/cleanups/{request['id']}/cancel").json()["status"] == "cancelled"
    assert riya.post(f"{API}/cleanups/{request['id']}/approve", json=PASSWORD).status_code == 409
    assert not cleanup_worker.work_once()


def test_all_four_cleanups(riya, aws):
    before = waste(riya)
    for name in ("hackathon-server", "old-project-data", "demo-ip", "before-upgrade"):
        cleanup = approve(riya, name)
        assert cleanup_worker.work_once()
        assert riya.get(cleanup).json()["status"] == "succeeded", riya.get(cleanup).json()

    server = aws.describe_instances(InstanceIds=[before["hackathon-server"]["resource_id"]])
    state = server["Reservations"][0]["Instances"][0]["State"]["Name"]
    assert state in ("stopping", "stopped")  # stopped, never deleted
    ids = [v["VolumeId"] for v in aws.describe_volumes()["Volumes"]]
    assert before["old-project-data"]["resource_id"] not in ids
    assert aws.describe_addresses()["Addresses"] == []

    dashboard = riya.get(f"{API}/dashboard").json()
    assert [f["resource_name"] for f in dashboard["open"]] == ["college-website"]
    assert dashboard["savings"] == {
        "cleanups": 4,
        "rupees_per_month": 4410,  # the dollars are added up first, then turned into rupees
        "rupees_so_far": 0,
        "is_upper_bound": True,  # a snapshot was part of it
    }
    assert history(riya)[0].startswith("Deleted snapshot before-upgrade")
    assert history(riya)[1].startswith("Approved: Delete snapshot before-upgrade")
    assert history(riya)[-2:] == [
        f"Switched cleanup on for AWS account {ACCOUNT}",
        f"Connected AWS account {ACCOUNT} with a read-only role",
    ]


def test_oversized_is_advice_only(riya):
    finding = waste(riya)["college-website"]
    assert finding["button"] is None and finding["smaller_type"] == "t3.micro"
    assert riya.post(f"{API}/findings/{finding['id']}/cleanup").status_code == 409


def test_stops_if_it_is_used_again(riya, aws):
    cleanup = approve(riya, "old-project-data")
    volume = riya.get(cleanup).json()["resource_id"]
    servers = aws.describe_instances()["Reservations"]
    aws.attach_volume(
        VolumeId=volume, InstanceId=servers[0]["Instances"][0]["InstanceId"], Device="/dev/sdf"
    )
    cleanup_worker.work_once()
    result = riya.get(cleanup).json()
    assert result["status"] == "failed" and "using it now" in result["error"]
    assert aws.describe_volumes(VolumeIds=[volume])["Volumes"]
    assert waste(riya)["old-project-data"]["cleanup"]["status"] == "failed"
    assert "Did not delete disk" in history(riya)[0]


def test_protected_things_are_left_alone(riya, aws):
    cleanup = approve(riya, "old-project-data")
    volume = riya.get(cleanup).json()["resource_id"]
    aws.create_tags(Resources=[volume], Tags=[{"Key": "CostGuardProtect", "Value": "true"}])
    cleanup_worker.work_once()
    assert "protected" in riya.get(cleanup).json()["error"]
    assert aws.describe_volumes(VolumeIds=[volume])["Volumes"]


def test_marked_as_needed_after_the_preview(riya, aws):
    """The approval is still open in another tab."""
    request = prepare(riya, "old-project-data")
    finding = waste(riya)["old-project-data"]["id"]
    assert riya.post(f"{API}/findings/{finding}/dismiss").status_code == 200
    assert riya.post(f"{API}/cleanups/{request['id']}/approve", json=PASSWORD).status_code == 409
    assert not cleanup_worker.work_once()

    riya.post(f"{API}/findings/{finding}/reopen")
    cleanup = approve(riya, "old-project-data")
    with new_session() as db:  # both clicks at the very same moment
        db.execute(update(Finding).where(Finding.id == finding).values(status="dismissed"))
        db.commit()
    cleanup_worker.work_once()
    assert "marked it as needed" in riya.get(cleanup).json()["error"]
    assert aws.describe_volumes(VolumeIds=[request["resource_id"]])["Volumes"]


def test_permanent_deletes_need_the_password(riya):
    url = f"{API}/cleanups/{prepare(riya, 'old-project-data')['id']}"
    assert riya.post(f"{url}/approve").status_code == 403
    for _ in range(5):
        assert riya.post(f"{url}/approve", json={"password": "a wrong guess"}).status_code == 403
    assert riya.post(f"{url}/approve", json=PASSWORD).status_code == 429  # no endless guessing
    assert riya.get(url).json()["status"] == "awaiting_approval"

    server = prepare(riya, "hackathon-server")["id"]  # can be undone, so no password
    assert riya.post(f"{API}/cleanups/{server}/approve").status_code == 202


def test_already_gone(riya, aws):
    cleanup = approve(riya, "old-project-data")
    aws.delete_volume(VolumeId=riya.get(cleanup).json()["resource_id"])
    cleanup_worker.work_once()
    assert riya.get(cleanup).json()["error"] == "It is already gone."


def test_old_requests_and_old_approvals_do_not_run(riya, aws):
    request = prepare(riya, "old-project-data")
    past = datetime.now(UTC) - timedelta(minutes=16)
    with new_session() as db:
        db.execute(update(Cleanup).values(expires_at=past))
        db.commit()
    assert riya.post(f"{API}/cleanups/{request['id']}/approve", json=PASSWORD).status_code == 409

    cleanup = approve(riya, "old-project-data")
    with new_session() as db:  # the worker was switched off for a while
        db.execute(update(Cleanup).where(Cleanup.status == "approved").values(approved_at=past))
        db.commit()
    cleanup_worker.work_once()
    assert "more than 15 minutes old" in riya.get(cleanup).json()["error"]
    assert aws.describe_volumes(VolumeIds=[request["resource_id"]])["Volumes"]


def test_switching_cleanup_off_stops_approved_cleanups(riya, aws):
    cleanup = approve(riya, "old-project-data")
    assert riya.delete(f"{riya.connection}/cleanup-role").json()["cleanup_status"] == "off"
    cleanup_worker.work_once()
    assert "switched off" in riya.get(cleanup).json()["error"]
    finding = waste(riya)["old-project-data"]["id"]
    assert riya.post(f"{API}/findings/{finding}/cleanup").status_code == 409


def test_interrupted_cleanup_is_never_repeated(riya, aws):
    cleanup = approve(riya, "old-project-data")
    with new_session() as db:
        run.take_next_cleanup(db)
        db.execute(update(Cleanup).values(started_at=datetime.now(UTC) - timedelta(hours=1)))
        db.commit()
    assert not cleanup_worker.work_once()
    assert "interrupted" in riya.get(cleanup).json()["error"]
    assert aws.describe_volumes(VolumeIds=[riya.get(cleanup).json()["resource_id"]])["Volumes"]


def test_pass_allows_one_action_on_one_thing(riya, monkeypatch):
    asked = []
    real = access._assume

    def remember(role_arn, *args, **options):
        asked.append((role_arn, json.loads(options["Policy"])["Statement"]))
        return real(role_arn, *args, **options)

    monkeypatch.setattr(access, "_assume", remember)
    cleanup = approve(riya, "old-project-data")
    volume = riya.get(cleanup).json()["resource_id"]
    cleanup_worker.work_once()
    [(looking_role, looking), (acting_role, acting)] = asked
    assert looking_role == acting_role == CLEANUP_ROLE
    assert looking[0]["Action"] == actions.READ_ACTIONS
    assert acting == [
        {
            "Effect": "Allow",
            "Action": ["ec2:DeleteVolume"],
            "Resource": f"arn:aws:ec2:ap-south-1:{ACCOUNT}:volume/{volume}",
        }
    ]


def test_saving_stops_when_the_server_is_started_again(riya, aws):
    cleanup = approve(riya, "hackathon-server")
    cleanup_worker.work_once()
    with new_session() as db:
        db.execute(update(Cleanup).values(finished_at=datetime.now(UTC) - timedelta(days=15)))
        db.commit()
    savings = riya.get(f"{API}/dashboard").json()["savings"]
    assert (savings["rupees_per_month"], savings["rupees_so_far"]) == (3038, 1519)  # half a month

    riya.post(f"{riya.connection}/scans")
    scan_worker.work_once()
    assert riya.get(f"{API}/dashboard").json()["savings"]["rupees_per_month"] == 3038

    aws.start_instances(InstanceIds=[riya.get(cleanup).json()["resource_id"]])
    riya.post(f"{riya.connection}/scans")
    scan_worker.work_once()
    savings = riya.get(f"{API}/dashboard").json()["savings"]
    assert (savings["rupees_per_month"], savings["rupees_so_far"]) == (0, 1519)
    assert "is running again" in history(riya)[0]


def test_other_people_cannot_touch_it(riya, log_in):
    request = prepare(riya, "old-project-data")
    arjun = log_in("arjun@example.com")
    for method, path in [
        ("GET", f"/cleanups/{request['id']}"),
        ("POST", f"/cleanups/{request['id']}/approve"),
        ("POST", f"/cleanups/{request['id']}/cancel"),
        ("POST", f"/findings/{waste(riya)['old-project-data']['id']}/cleanup"),
    ]:
        assert arjun.request(method, API + path).status_code == 404
    assert (
        arjun.put(f"{riya.connection}/cleanup-role", json={"role_arn": CLEANUP_ROLE}).status_code
        == 404
    )
    assert arjun.delete(f"{riya.connection}/cleanup-role").status_code == 404
    assert arjun.get(f"{riya.connection}/cleanup-template").status_code == 404
    assert history(arjun) == []


def test_cleanup_role_rules(riya, monkeypatch):
    def put(arn):
        return riya.put(f"{riya.connection}/cleanup-role", json={"role_arn": arn})

    assert put(SCAN_ROLE).status_code == 400
    assert put("arn:aws:iam::999999999999:role/CloudCostGuardCleanup").status_code == 400

    monkeypatch.setattr(access, "_assume", lambda *_, **__: fake_credentials())
    assert put(CLEANUP_ROLE).status_code == 202
    cleanup_worker.work_once()  # this role opens without the code
    answer = riya.get(riya.connection).json()
    assert answer["cleanup_status"] == "failed" and "not safe" in answer["cleanup_error"]


def fake_credentials():
    return {"AccessKeyId": "a", "SecretAccessKey": "b", "SessionToken": "c"}


def test_cleanup_can_be_left_out_of_a_setup(riya, monkeypatch):
    monkeypatch.setattr(settings, "cleanup_available", False)
    assert riya.get(riya.connection).json()["cleanup_available"] is False
    assert riya.get(f"{riya.connection}/cleanup-template").status_code == 409
    put = riya.put(f"{riya.connection}/cleanup-role", json={"role_arn": CLEANUP_ROLE})
    assert put.status_code == 409


def test_role_file(riya):
    connection = riya.get(riya.connection).json()
    template = riya.get(f"{riya.connection}/cleanup-template").text
    assert connection["cleanup_external_id"] in template
    assert connection["external_id"] not in template
    assert "https://ccg.test/aws/cleanup" in template and "{" not in template
    for action in actions.ACTIONS.values():
        assert f"- {action.permission}\n" in template
    for permission in actions.READ_ACTIONS:
        assert f"- {permission}\n" in template
    assert "Terminate" not in template


# The last look at a server, with made-up answers from AWS.


class PretendClient:
    def __init__(self, server, cpu=2):
        self.server = {"State": {"Name": "running"}, "InstanceId": "i-1"} | server
        self.cpu = cpu

    def describe_instances(self, **_):
        return {"Reservations": [{"Instances": [self.server]}]}

    def get_metric_statistics(self, **_):
        midnight = NOW.replace(hour=0)
        return {
            "Datapoints": [
                {"Timestamp": midnight - timedelta(days=d), "Average": self.cpu, "Maximum": 9}
                for d in range(1, 15)
            ]
        }


@pytest.mark.parametrize(
    ("server", "cpu", "message"),
    [
        ({}, 30, "used again"),
        ({"State": {"Name": "stopped"}}, 2, "not running"),
        ({"Tags": [{"Key": "CostGuardProtect", "Value": "true"}]}, 2, "protected"),
        ({"Tags": [{"Key": "costguardprotect", "Value": "TRUE "}]}, 2, "protected"),
        ({"Tags": [{"Key": "aws:autoscaling:groupName", "Value": "g"}]}, 2, "Auto Scaling"),
    ],
)
def test_server_is_not_stopped(server, cpu, message):
    client = PretendClient(server, cpu)
    with pytest.raises(actions.CleanupStopped, match=message):
        actions.ACTIONS["stop_instance"].check(client, client, "i-1", NOW)


def test_idle_server_passes_the_last_look():
    client = PretendClient({})
    actions.ACTIONS["stop_instance"].check(client, client, "i-1", NOW)


def test_aws_refusals_are_explained():
    def error(code):
        return ClientError({"Error": {"Code": code}}, "DeleteVolume")

    assert "already gone" in run._explain(error("InvalidVolume.NotFound"))
    assert "did not allow" in run._explain(error("UnauthorizedOperation"))
    assert "VolumeInUse" in run._explain(error("VolumeInUse"))


# What the database refuses, even if our code has a bug.


def test_database_refuses_cleanup_without_approval(riya):
    request = prepare(riya, "old-project-data")
    with new_session() as db, pytest.raises(IntegrityError):
        db.execute(update(Cleanup).where(Cleanup.id == request["id"]).values(status="running"))


@pytest.mark.parametrize(
    "change", ["UPDATE audit_log SET event = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"]
)
def test_history_cannot_be_changed_even_by_the_owner(owner, change):
    with owner.connect() as db, pytest.raises(DBAPIError, match="append-only"):
        db.execute(text(change))


def test_scan_does_not_bring_back_what_was_just_cleaned(riya):
    approve(riya, "old-project-data")
    cleanup_worker.work_once()
    with new_session() as db:
        cleaned = db.scalar(select(Finding).where(Finding.status == "cleaned"))
        connection = db.scalar(select(AwsConnection))
        seen = Waste("unattached_ebs", cleaned.resource_id, "old-project-data", 9, {})
        looked_at = cleaned.closed_at - timedelta(seconds=1)
        _save(db, connection, cleaned.region, [seen], looked_at)
        db.commit()
    assert "old-project-data" not in waste(riya)


def test_dashboard_shows_the_newest_cleanup_that_did_not_work(riya):
    first = prepare(riya, "old-project-data")["id"]
    with new_session() as db:
        db.execute(update(Cleanup).values(status="failed", error="First"))
        db.commit()
    second = prepare(riya, "old-project-data")["id"]
    with new_session() as db:
        db.execute(
            update(Cleanup).where(Cleanup.id == second).values(status="failed", error="Second")
        )
        db.commit()
    assert first != second
    findings = riya.get(f"{API}/dashboard").json()["open"]
    shown = {f["resource_name"]: f["cleanup"] and f["cleanup"]["error"] for f in findings}
    assert shown.pop("old-project-data") == "Second"
    assert set(shown.values()) == {None}
