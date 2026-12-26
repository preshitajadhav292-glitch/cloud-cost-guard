import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from sqlalchemy import event, select, text, update

from app.aws import passes
from app.database import engine, new_session
from app.models import AwsConnection, Finding, Scan, User
from app.scanner import prices, queue, rules, run
from app.workers import stop
from app.workers.scan import work_once
from dev import fake_aws

API = "/api/v1"
MUMBAI = fake_aws.MUMBAI
ROLE = f"arn:aws:iam::{fake_aws.ACCOUNT}:role/CloudCostGuardScan"
NOW = datetime(2026, 12, 25, 10, tzinfo=UTC)


# Rules, tested one at a time with made-up answers from AWS.


class Pages:
    def __init__(self, answer):
        self.answer = answer

    def paginate(self, **_):
        return [self.answer]


class PretendClient:
    """Gives fixed answers, so a test can check the exact edge of a rule."""

    def __init__(self, **answers):
        self.answers = answers

    def get_paginator(self, name):
        return Pages(self.answers[name])

    def describe_addresses(self):
        return self.answers["describe_addresses"]

    def get_metric_statistics(self, **_):
        return self.answers["cpu"]


def cpu(days: list[tuple[float, float]]):
    """One (average, peak) pair for each day, with yesterday last."""
    midnight = NOW.replace(hour=0)
    points = [
        {"Timestamp": midnight - timedelta(days=len(days) - i), "Average": a, "Maximum": m}
        for i, (a, m) in enumerate(days)
    ]
    return PretendClient(cpu={"Datapoints": points[::-1]})  # AWS sends them in no fixed order


def server(**extra):
    details = {"InstanceId": "i-1", "InstanceType": "t3.medium"} | extra
    return PretendClient(describe_instances={"Reservations": [{"Instances": [details]}]})


def price(item):
    return {
        "ec2:t3.medium:RunInstances": Decimal("0.0448"),
        "ec2:t3.small:RunInstances": Decimal("0.0224"),
        "ec2:t3.medium:RunInstances:0002": Decimal("0.0632"),
        "snapshot": Decimal("0.05"),
    }.get(item)


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        ([(2, 9)] * 14, ["idle_ec2"]),  # idle, and not counted as oversized too
        ([(2, 90)] * 7, ["idle_ec2"]),
        ([(2, 90)] * 6, []),  # not enough days to be sure
        ([(2, 90)] * 6 + [(5, 90)], []),  # 5% is not under 5%
        ([(20, 39)] * 14, ["oversized_ec2"]),
        ([(20, 39)] * 13 + [(20, 40)], []),
        ([(20, 39)] * 13, []),
        ([], []),
    ],
)
def test_idle_and_oversized(days, expected):
    assert [w.rule for w in rules.servers(server(), cpu(days), price, NOW)] == expected


def test_server_costs():
    [idle] = rules.servers(server(), cpu([(2, 9)] * 14), price, NOW)
    assert idle.monthly_usd == Decimal("32.704")  # 0.0448 x 730 hours
    [oversized] = rules.servers(server(), cpu([(20, 39)] * 14), price, NOW)
    assert oversized.monthly_usd == Decimal("16.352")  # only the difference is wasted
    windows = server(UsageOperation="RunInstances:0002")
    [idle] = rules.servers(windows, cpu([(2, 9)] * 14), price, NOW)
    assert idle.monthly_usd == Decimal("46.136")


def test_spot_servers_and_unknown_smaller_sizes_are_left_out():
    spot = server(InstanceLifecycle="spot")
    assert not list(rules.servers(spot, cpu([(2, 9)] * 14), price, NOW))
    metal = server(InstanceType="m5.metal")
    prices_metal = {"ec2:m5.metal:RunInstances": Decimal(4)}.get
    assert not list(rules.servers(metal, cpu([(20, 39)] * 14), prices_metal, NOW))


def test_snapshot_age_and_archive():
    def snapshot(name, days, **extra):
        return {
            "SnapshotId": name,
            "StartTime": NOW - timedelta(days=days),
            "VolumeSize": 40,
            "State": "completed",
        } | extra

    ec2 = PretendClient(
        describe_images={
            "Images": [
                {"ImageId": "ami-1", "BlockDeviceMappings": [{"Ebs": {"SnapshotId": "old"}}, {}]}
            ]
        },
        describe_snapshots={
            "Snapshots": [
                snapshot("new", 30),
                snapshot("old", 31),
                snapshot("archived", 90, StorageTier="archive"),
            ]
        },
    )
    [waste] = rules.old_snapshots(ec2, None, price, NOW)
    assert (waste.resource_id, waste.monthly_usd) == ("old", 2)
    assert waste.is_upper_bound and waste.evidence["used_by_image"] == "ami-1"


def test_only_loose_addresses_count():
    ec2 = PretendClient(
        describe_addresses={
            "Addresses": [
                {"AllocationId": "loose", "PublicIp": "1.1.1.1", "PublicIpv4Pool": "amazon"},
                {"AllocationId": "used", "PublicIp": "1.1.1.2", "AssociationId": "a"},
                {"AllocationId": "own", "PublicIp": "1.1.1.3", "PublicIpv4Pool": "ipv4pool-1"},
            ]
        }
    )
    [waste] = rules.unused_addresses(ec2, None, price, NOW)
    assert (waste.resource_id, waste.monthly_usd) == ("loose", Decimal("3.65"))


@pytest.mark.parametrize(
    ("item", "expected"),
    [("ebs:gp3", "0.0912"), ("ebs:standard", "0.08"), ("ebs:io1", "0.131"), ("snapshot", "0.05")],
)
def test_right_price_is_picked(monkeypatch, item, expected):
    """AWS answers with several similar prices. These are real ones for Mumbai."""

    def product(usage_type, usd):
        term = {"priceDimensions": {"d": {"pricePerUnit": {"USD": usd}}}}
        return json.dumps(
            {
                "product": {"attributes": {"usagetype": usage_type}},
                "terms": {"OnDemand": {"t": term}},
            }
        )

    answer = [
        product("APS3-EBS:VolumeUsage.MULTI_AZ_1.gp3", "0.1824"),
        product("APS3-EBS:VolumeUsage.gp3", "0.0912"),
        product("APS3-EBS:VolumeUsage", "0.08"),
        product("APS3-EBS:VolumeUsage.piops", "0.131"),
        product("APS3-EBS:SnapshotArchiveStorage", "0.0125"),
        product("APS3-EBS:SnapshotUsage.outposts", "0.027"),
        product("APS3-EBS:SnapshotUsage", "0.05"),
    ]
    client = PretendClient(get_products={"PriceList": answer})
    with new_session() as db:
        db.execute(text("DELETE FROM price_cache"))
        db.commit()
        assert prices.get_price(db, client, MUMBAI, item) == Decimal(expected)
        client.answers = {}  # the second time it comes from our own table
        assert prices.get_price(db, client, MUMBAI, item) == Decimal(expected)


# Whole scans, against the pretend AWS.


def connect(client) -> str:
    connection = client.post(f"{API}/connections").json()["id"]
    account = {"account_number": fake_aws.ACCOUNT}
    response = client.post(f"{API}/connections/{connection}/verify", json=account)
    assert response.status_code == 202, response.text
    return f"{API}/connections/{connection}"


def names(findings):
    return [f["resource_name"] for f in findings]


def test_first_scan_finds_the_sample_waste(aws, log_in):
    riya = log_in()
    connection = connect(riya)
    assert work_once() and not work_once()

    assert riya.get(connection).json()["status"] == "active"
    dashboard = riya.get(f"{API}/dashboard").json()
    assert [(f["resource_name"], f["rupees_per_month"]) for f in dashboard["open"]] == [
        ("hackathon-server", 3038),
        ("old-project-data", 847),
        ("college-website", 759),
        ("demo-ip", 339),
        ("before-upgrade", 186),
    ]
    assert dashboard["rupees_per_month"] == 5169


def test_second_scan_updates_instead_of_adding(aws, log_in):
    riya = log_in()
    connection = connect(riya)
    work_once()
    server_id, disk_id = [f["id"] for f in riya.get(f"{API}/dashboard").json()["open"][:2]]
    assert riya.post(f"{API}/findings/{server_id}/dismiss").status_code == 200

    volumes = aws.describe_volumes(Filters=[{"Name": "status", "Values": ["available"]}])
    aws.delete_volume(VolumeId=volumes["Volumes"][0]["VolumeId"])
    assert riya.post(f"{connection}/scans").status_code == 202
    work_once()

    dashboard = riya.get(f"{API}/dashboard").json()
    assert names(dashboard["open"]) == ["college-website", "demo-ip", "before-upgrade"]
    assert names(dashboard["dismissed"]) == ["hackathon-server"]  # still marked as needed
    assert riya.post(f"{API}/findings/{disk_id}/reopen").status_code == 409  # it is gone
    assert riya.post(f"{API}/findings/{server_id}/reopen").json()["status"] == "open"


def test_account_with_a_lot_of_waste(aws, log_in):
    for _ in range(30):
        aws.create_volume(AvailabilityZone=f"{MUMBAI}a", Size=1, VolumeType="gp3")
    riya = log_in()
    connect(riya)
    work_once()
    dashboard = riya.get(f"{API}/dashboard").json()
    assert dashboard["connections"][0]["last_scan"]["status"] == "succeeded"
    assert len(dashboard["open"]) == 35  # these 30 and the 5 sample ones


def test_a_failed_check_closes_nothing(aws, log_in, monkeypatch):
    riya = log_in()
    connection = connect(riya)
    work_once()

    def refused(*_):
        raise ClientError({"Error": {"Code": "RequestLimitExceeded"}}, "DescribeVolumes")

    checks = [
        (refused if check is rules.unattached_volumes else check, r) for check, r in run.CHECKS
    ]
    monkeypatch.setattr(run, "CHECKS", checks)
    riya.post(f"{connection}/scans")
    work_once()

    assert "old-project-data" in names(riya.get(f"{API}/dashboard").json()["open"])
    assert riya.get(connection).json()["last_scan"]["status"] == "partial"


def test_role_that_does_not_check_the_code_is_refused(aws, log_in, monkeypatch):
    real_sign = passes.sign
    monkeypatch.setattr(passes, "sign", lambda job, code: real_sign(job, "ccg-any-code"))
    riya = log_in()
    connection = connect(riya)
    work_once()
    answer = riya.get(connection).json()
    assert answer["status"] == "failed" and "not safe" in answer["last_error"]
    assert riya.get(f"{API}/dashboard").json()["open"] == []


@pytest.mark.parametrize("code", ["AccessDenied", "InvalidIdentityToken"])
def test_failed_role_can_be_corrected(aws, log_in, monkeypatch, code):
    def refused(*_, **__):
        raise ClientError({"Error": {"Code": code}}, "AssumeRoleWithWebIdentity")

    riya = log_in()
    with monkeypatch.context() as patch:
        patch.setattr("app.aws.access._assume", refused)
        connection = connect(riya)
        work_once()
    assert "did not let us" in riya.get(connection).json()["last_error"]
    assert connect(riya) == connection  # the same connection continues
    work_once()
    assert riya.get(connection).json()["status"] == "active"


def test_disconnecting_during_a_scan_wins(aws, log_in, monkeypatch):
    riya = log_in()
    connection = connect(riya)
    real_open = run.open_scan_session

    def open_slowly(row):
        riya.delete(connection)
        return real_open(row)

    monkeypatch.setattr(run, "open_scan_session", open_slowly)
    work_once()
    assert riya.get(f"{API}/connections").json() == []
    with new_session() as db:
        assert db.scalar(select(AwsConnection.status)) == "disconnected"
        assert not db.scalars(select(Finding)).all()


def test_other_people_cannot_see_or_change_anything(aws, log_in):
    riya, arjun = log_in(), log_in("arjun@example.com")
    connection = connect(riya)
    work_once()
    finding = riya.get(f"{API}/dashboard").json()["open"][0]["id"]

    assert arjun.get(f"{API}/dashboard").json()["open"] == []
    assert arjun.get(f"{API}/connections").json() == []
    for method, path in [
        ("GET", connection),
        ("GET", f"{connection}/template"),
        ("POST", f"{connection}/scans"),
        ("DELETE", connection),
        ("POST", f"{API}/findings/{finding}/dismiss"),
    ]:
        assert arjun.request(method, path).status_code == 404
    account = {"account_number": fake_aws.ACCOUNT}
    assert arjun.post(f"{connection}/verify", json=account).status_code == 404


def test_login_is_needed(client):
    for path in ("/dashboard", "/connections"):
        assert client.get(API + path).status_code == 401


@pytest.mark.parametrize(
    "number",
    ["", "12345", "1234567890123", "१२३४५६७८९०१२", "arn:aws:iam::123456789012:role/Admin"],
)
def test_wrong_account_numbers_are_refused(log_in, number):
    riya = log_in()
    connection = riya.post(f"{API}/connections").json()["id"]
    account = {"account_number": number}
    response = riya.post(f"{API}/connections/{connection}/verify", json=account)
    assert response.status_code == 400


def test_account_number_can_be_typed_the_way_aws_shows_it(log_in):
    riya = log_in()
    connection = riya.post(f"{API}/connections").json()["id"]
    account = {"account_number": " 1234-5678 9012 "}
    answer = riya.post(f"{API}/connections/{connection}/verify", json=account)
    assert answer.json()["aws_account_id"] == "123456789012"
    with new_session() as db:
        assert db.scalar(select(AwsConnection.scan_role_arn)) == ROLE


def test_command_holds_the_same_role_as_the_file(aws, log_in):
    riya = log_in()
    connection = riya.post(f"{API}/connections").json()
    command = connection["setup_command"]
    template = riya.get(f"{API}/connections/{connection['id']}/template").text
    assert template.strip() == command.split("<<'END'\n")[1].split("\nEND\n")[0]
    assert f"--parameter-overrides ExternalId={connection['external_id']} " in command

    done = connect(riya)
    work_once()
    assert riya.get(done).json()["setup_command"] is None  # not needed any more


def test_role_file_is_read_only_and_personal(log_in):
    riya = log_in()
    connection = riya.post(f"{API}/connections").json()
    assert riya.post(f"{API}/connections").json()["id"] == connection["id"]  # not a second one
    template = riya.get(f"{API}/connections/{connection['id']}/template").text
    assert connection["external_id"] in template and "https://ccg.test/aws/scan" in template
    assert "{" not in template
    actions = [line.strip("- ") for line in template.splitlines() if " - ec2:" in line]
    assert len(actions) == 6 and all(a.startswith("ec2:Describe") for a in actions)


# The to-do list.


@pytest.fixture
def connection_id():
    with new_session() as db:
        user = User(full_name="Riya", email="riya@example.com", password_hash="x")
        db.add(user)
        db.flush()
        connection = AwsConnection(
            user_id=user.id,
            external_id="ccg-1",
            scan_role_arn=ROLE,
            aws_account_id=fake_aws.ACCOUNT,
            status="active",
        )
        db.add(connection)
        db.commit()
        return connection.id


def test_one_scan_at_a_time_for_each_account(connection_id):
    with new_session() as db:
        assert queue.queue_daily_scans(db) == 1
        assert queue.queue_daily_scans(db) == 0


def test_daily_scans_keep_working_for_weeks(connection_id):
    # PostgreSQL changes how it runs a repeated query after about ten times on one connection.
    with engine.connect() as connection, new_session(bind=connection) as db:
        for _ in range(20):
            assert queue.queue_daily_scans(db) == 1
            yesterday = Scan.queued_at - timedelta(days=1)
            db.execute(update(Scan).values(status="succeeded", queued_at=yesterday))
            db.commit()


def test_two_workers_never_take_the_same_scan(connection_id):
    with new_session() as db:
        queue.queue_daily_scans(db)
    with engine.connect() as first_worker, new_session() as second_worker:
        first_worker.exec_driver_sql("SELECT * FROM scans FOR UPDATE")
        assert queue.take_next_scan(second_worker) is None  # and it does not wait either


def test_crashed_scan_is_tried_three_times(connection_id):
    with new_session() as db:
        queue.queue_daily_scans(db)
        for _ in range(queue.MAX_ATTEMPTS):
            assert queue.take_next_scan(db)
            db.execute(update(Scan).values(started_at=datetime.now(UTC) - timedelta(hours=1)))
            db.commit()
            queue.retry_stuck_scans(db)
        assert queue.take_next_scan(db) is None
        assert db.scalar(select(Scan.status)) == "failed"


def break_aws(monkeypatch):
    def no_answer(_):
        raise EndpointConnectionError(endpoint_url="https://sts.example")

    monkeypatch.setattr(run, "open_scan_session", no_answer)


def test_failed_daily_scan_is_tried_again_later(connection_id, monkeypatch):
    break_aws(monkeypatch)
    with new_session() as db:
        queue.queue_daily_scans(db)
        for minutes in (10, 20):
            assert work_once()
            scan = db.scalar(select(Scan).execution_options(populate_existing=True))
            assert scan.status == "queued"
            wait = scan.queued_at - datetime.now(UTC)
            assert timedelta(minutes=minutes - 1) < wait <= timedelta(minutes=minutes)
            assert not work_once()  # not before its time
            queue.do_not_wait(db, db.get(AwsConnection, connection_id))
            db.commit()
        assert work_once()
        assert db.scalar(select(Scan.status)) == "failed"  # after three tries


def test_manual_scan_fails_straight_away(connection_id, monkeypatch):
    break_aws(monkeypatch)
    with new_session() as db:
        queue.queue_scan(db, db.get(AwsConnection, connection_id), "manual")
        db.commit()
        work_once()
        assert db.scalar(select(Scan.status)) == "failed"  # someone is watching and can press again


def test_stopping_puts_the_scan_back(aws, log_in):
    riya = log_in()
    connection = connect(riya)
    stop.asked.set()
    try:
        assert not work_once()
    finally:
        stop.asked.clear()
    assert riya.get(connection).json()["last_scan"]["status"] == "queued"
    assert work_once()  # the next worker does all of it
    assert riya.get(connection).json()["last_scan"]["status"] == "succeeded"
    assert len(riya.get(f"{API}/dashboard").json()["open"]) == 5


def test_every_region_is_looked_at(aws, log_in, monkeypatch):
    regions = ["us-east-1", "eu-west-1", MUMBAI, "us-west-2", "ap-southeast-1", "sa-east-1"]
    monkeypatch.setattr(run, "_regions", lambda _: regions)
    for region in regions:
        boto3.client("ec2", region_name=region).allocate_address(Domain="vpc")
    riya = log_in()
    connection = connect(riya)
    work_once()
    assert riya.get(connection).json()["last_scan"]["status"] == "succeeded"
    found = riya.get(f"{API}/dashboard").json()["open"]
    assert {finding["region"] for finding in found} == set(regions)
    assert len(found) == 5 + len(regions)  # the sample waste, and one address in each


def test_a_scan_that_takes_too_long_keeps_what_it_found(aws, log_in, monkeypatch):
    regions = [MUMBAI, "us-east-1"]
    monkeypatch.setattr(run, "_regions", lambda _: regions)
    monkeypatch.setattr(run, "REGIONS_AT_ONCE", 1)
    riya = log_in()
    connection = connect(riya)
    work_once()
    real_save, now = run._save, [0]

    def slow_save(*details):
        real_save(*details)
        now[0] = run.TIME_LIMIT + 1

    monkeypatch.setattr(run, "_save", slow_save)
    monkeypatch.setattr(run, "time", SimpleNamespace(monotonic=lambda: now[0]))
    riya.post(f"{connection}/scans")
    work_once()
    scan = riya.get(connection).json()["last_scan"]
    assert scan["status"] == "partial" and scan["has_errors"]
    with new_session() as db:
        newest = select(Scan.region_errors).order_by(Scan.queued_at.desc()).limit(1)
        assert db.scalar(newest) == {region: ["out of time"] for region in regions}
    assert len(riya.get(f"{API}/dashboard").json()["open"]) == 5  # nothing is called gone


def test_a_long_list_needs_no_more_questions_to_the_database(aws, log_in):
    riya = log_in()
    connect(riya)
    work_once()
    asked = []
    event.listen(engine, "before_cursor_execute", lambda *details: asked.append(details[2]))

    def count() -> int:
        asked.clear()
        assert riya.get(f"{API}/dashboard").status_code == 200
        return len(asked)

    few = count()
    with new_session() as db:
        connection_id = db.scalar(select(AwsConnection.id))
        found = [
            rules.Waste("unused_eip", f"eip-{n}", None, Decimal(1), {"public_ip": ""})
            for n in range(50)
        ]
        run._save(db, db.get(AwsConnection, connection_id), MUMBAI, found, NOW)
        db.commit()
    assert count() == few
