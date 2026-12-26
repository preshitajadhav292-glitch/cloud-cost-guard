"""The five waste rules. Each one looks at one region and returns what it found."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

HOURS_PER_MONTH = 730
IDLE_DAYS = 7
IDLE_CPU = 5  # percent, average for each day
OVERSIZED_DAYS = 14
OVERSIZED_CPU = 40  # percent, highest moment in the period
SNAPSHOT_DAYS = 30

# AWS charges the same for every public IPv4 address in every region.
# https://aws.amazon.com/vpc/pricing/
ELASTIC_IP_USD_PER_HOUR = Decimal("0.005")

SIZES = [
    "nano",
    "micro",
    "small",
    "medium",
    "large",
    "xlarge",
    "2xlarge",
    "4xlarge",
    "8xlarge",
    "16xlarge",
    "32xlarge",
]

# Gives the price in dollars for an item in this region, or None if AWS does not sell it there.
# Items look like "ec2:t3.medium:RunInstances", "ebs:gp3" and "snapshot".
Price = Callable[[str], Decimal | None]


@dataclass
class Waste:
    rule: str
    resource_id: str
    name: str | None
    monthly_usd: Decimal
    evidence: dict
    is_upper_bound: bool = False


class PriceMissing(Exception):
    pass


def _name(resource: dict) -> str | None:
    return next((t["Value"] for t in resource.get("Tags", []) if t["Key"] == "Name"), None)


def _need(price: Price, item: str) -> Decimal:
    usd = price(item)
    if usd is None:
        raise PriceMissing(f"No price for {item}")
    return usd


def daily_cpu(cloudwatch, instance_id: str, now: datetime) -> list[dict]:
    """CPU for each of the last 14 full days, oldest first. Days when it was off are missing."""
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    points = cloudwatch.get_metric_statistics(
        Namespace="AWS/EC2",
        MetricName="CPUUtilization",
        Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
        StartTime=today - timedelta(days=OVERSIZED_DAYS),
        EndTime=today,
        Period=86400,
        Statistics=["Average", "Maximum"],
    )["Datapoints"]
    return sorted(points, key=lambda point: point["Timestamp"])


def is_idle(days: list[dict], now: datetime) -> bool:
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week = [day for day in days if day["Timestamp"] >= midnight - timedelta(days=IDLE_DAYS)]
    return len(week) == IDLE_DAYS and all(day["Average"] < IDLE_CPU for day in week)


def _one_size_smaller(instance_type: str, operation: str, price: Price):
    family, _, size = instance_type.partition(".")
    if size not in SIZES[1:]:
        return None
    smaller = f"{family}.{SIZES[SIZES.index(size) - 1]}"
    usd = price(f"ec2:{smaller}:{operation}")
    return (smaller, usd) if usd is not None else None


def servers(ec2, cloudwatch, price: Price, now: datetime) -> Iterator[Waste]:
    """Idle and oversized servers. One server is never counted as both."""
    pages = ec2.get_paginator("describe_instances").paginate(
        Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
    )
    for page in pages:
        for server in (s for r in page["Reservations"] for s in r["Instances"]):
            if server.get("InstanceLifecycle") == "spot":
                continue  # spot prices change all the time, so we cannot say what it costs
            days = daily_cpu(cloudwatch, server["InstanceId"], now)
            idle = is_idle(days, now)
            is_quiet = len(days) == OVERSIZED_DAYS and all(
                d["Maximum"] < OVERSIZED_CPU for d in days
            )
            if not (idle or is_quiet):
                continue

            instance_type = server["InstanceType"]
            # Names the operating system and licence, which change the price.
            operation = server.get("UsageOperation") or "RunInstances"
            hourly = _need(price, f"ec2:{instance_type}:{operation}")
            common = {"resource_id": server["InstanceId"], "name": _name(server)}
            if idle:
                yield Waste(
                    rule="idle_ec2",
                    monthly_usd=hourly * HOURS_PER_MONTH,
                    evidence={
                        "instance_type": instance_type,
                        "highest_daily_cpu": round(max(d["Average"] for d in days[-IDLE_DAYS:]), 1),
                    },
                    **common,
                )
            elif smaller := _one_size_smaller(instance_type, operation, price):
                yield Waste(
                    rule="oversized_ec2",
                    monthly_usd=(hourly - smaller[1]) * HOURS_PER_MONTH,
                    evidence={
                        "instance_type": instance_type,
                        "smaller_type": smaller[0],
                        "highest_cpu": round(max(d["Maximum"] for d in days), 1),
                    },
                    **common,
                )


def unattached_volumes(ec2, cloudwatch, price: Price, now: datetime) -> Iterator[Waste]:
    pages = ec2.get_paginator("describe_volumes").paginate(
        Filters=[{"Name": "status", "Values": ["available"]}]
    )
    for page in pages:
        for volume in page["Volumes"]:
            kind, size = volume["VolumeType"], volume["Size"]
            yield Waste(
                rule="unattached_ebs",
                resource_id=volume["VolumeId"],
                name=_name(volume),
                monthly_usd=_need(price, f"ebs:{kind}") * size,
                evidence={"volume_type": kind, "size_gb": size},
            )


def unused_addresses(ec2, cloudwatch, price: Price, now: datetime) -> Iterator[Waste]:
    for address in ec2.describe_addresses()["Addresses"]:
        in_use = address.get("AssociationId") or address.get("InstanceId")
        is_theirs = (
            address.get("PublicIpv4Pool", "amazon") != "amazon"
        )  # brought to AWS by the user
        if in_use or is_theirs:
            continue
        yield Waste(
            rule="unused_eip",
            resource_id=address["AllocationId"],
            name=_name(address),
            monthly_usd=ELASTIC_IP_USD_PER_HOUR * HOURS_PER_MONTH,
            evidence={"public_ip": address["PublicIp"]},
        )


def old_snapshots(ec2, cloudwatch, price: Price, now: datetime) -> Iterator[Waste]:
    image_of = {
        disk["Ebs"]["SnapshotId"]: image["ImageId"]
        for page in ec2.get_paginator("describe_images").paginate(Owners=["self"])
        for image in page["Images"]
        for disk in image.get("BlockDeviceMappings", [])
        if disk.get("Ebs", {}).get("SnapshotId")
    }
    for page in ec2.get_paginator("describe_snapshots").paginate(OwnerIds=["self"]):
        for snapshot in page["Snapshots"]:
            age = (now - snapshot["StartTime"]).days
            is_archived = snapshot.get("StorageTier") == "archive"  # already in cheap storage
            if age <= SNAPSHOT_DAYS or is_archived or snapshot["State"] != "completed":
                continue
            size = snapshot["VolumeSize"]
            yield Waste(
                rule="old_snapshot",
                resource_id=snapshot["SnapshotId"],
                name=_name(snapshot),
                monthly_usd=_need(price, "snapshot") * size,
                is_upper_bound=True,
                evidence={
                    "size_gb": size,
                    "age_days": age,
                    "used_by_image": image_of.get(snapshot["SnapshotId"]),
                },
            )


# Which rules each check covers, so that a finding is closed only when its check really ran.
CHECKS = [
    (servers, ("idle_ec2", "oversized_ec2")),
    (unattached_volumes, ("unattached_ebs",)),
    (unused_addresses, ("unused_eip",)),
    (old_snapshots, ("old_snapshot",)),
]
