"""The four things the cleanup worker can do, each with a last look before doing it."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from app.scanner.rules import SNAPSHOT_DAYS, daily_cpu, is_idle

PROTECT_TAG = "CostGuardProtect"

READ_ACTIONS = [
    "ec2:DescribeInstances",
    "ec2:DescribeVolumes",
    "ec2:DescribeAddresses",
    "ec2:DescribeSnapshots",
    "ec2:DescribeImages",
    "cloudwatch:GetMetricStatistics",
]


class CleanupStopped(Exception):
    """We decided not to go ahead. The message is shown to the user."""


def _refuse_if_protected(resource: dict) -> None:
    for tag in resource.get("Tags", []):
        # People type True or TRUE too. When in doubt, protect it.
        is_ours = tag["Key"].strip().lower() == PROTECT_TAG.lower()
        if is_ours and tag["Value"].strip().lower() == "true":
            raise CleanupStopped(f"It is protected by the tag {PROTECT_TAG}.")


def _check_server(ec2, cloudwatch, server_id: str, now: datetime) -> None:
    [reservation] = ec2.describe_instances(InstanceIds=[server_id])["Reservations"]
    [server] = reservation["Instances"]
    _refuse_if_protected(server)
    if server["State"]["Name"] != "running":
        raise CleanupStopped("It is not running any more.")
    if any(tag["Key"] == "aws:autoscaling:groupName" for tag in server.get("Tags", [])):
        # Auto Scaling would delete the stopped server and start a new one.
        raise CleanupStopped("It belongs to an Auto Scaling group. Make the group smaller instead.")
    if not is_idle(daily_cpu(cloudwatch, server_id, now), now):
        raise CleanupStopped("It is being used again.")


def _check_volume(ec2, cloudwatch, volume_id: str, now: datetime) -> None:
    [volume] = ec2.describe_volumes(VolumeIds=[volume_id])["Volumes"]
    _refuse_if_protected(volume)
    if volume["State"] != "available":
        raise CleanupStopped("A server is using it now.")


def _check_address(ec2, cloudwatch, allocation_id: str, now: datetime) -> None:
    [address] = ec2.describe_addresses(AllocationIds=[allocation_id])["Addresses"]
    _refuse_if_protected(address)
    if address.get("AssociationId") or address.get("InstanceId"):
        raise CleanupStopped("Something is using it now.")


def _check_snapshot(ec2, cloudwatch, snapshot_id: str, now: datetime) -> None:
    [snapshot] = ec2.describe_snapshots(SnapshotIds=[snapshot_id])["Snapshots"]
    _refuse_if_protected(snapshot)
    if (now - snapshot["StartTime"]).days <= SNAPSHOT_DAYS:
        raise CleanupStopped("It is not old enough to be waste.")
    images = ec2.describe_images(
        Owners=["self"],
        Filters=[{"Name": "block-device-mapping.snapshot-id", "Values": [snapshot_id]}],
    )["Images"]
    if images:
        raise CleanupStopped(f"The machine image {images[0]['ImageId']} needs it.")


@dataclass(frozen=True)
class Action:
    permission: str
    arn: str
    check: Callable
    run: Callable


ACTIONS = {
    "stop_instance": Action(
        permission="ec2:StopInstances",
        arn="arn:aws:ec2:{region}:{account}:instance/{id}",
        check=_check_server,
        run=lambda ec2, item: ec2.stop_instances(InstanceIds=[item]),
    ),
    "delete_volume": Action(
        permission="ec2:DeleteVolume",
        arn="arn:aws:ec2:{region}:{account}:volume/{id}",
        check=_check_volume,
        run=lambda ec2, item: ec2.delete_volume(VolumeId=item),
    ),
    "release_address": Action(
        permission="ec2:ReleaseAddress",
        arn="arn:aws:ec2:{region}:{account}:elastic-ip/{id}",
        check=_check_address,
        run=lambda ec2, item: ec2.release_address(AllocationId=item),
    ),
    "delete_snapshot": Action(
        permission="ec2:DeleteSnapshot",
        arn="arn:aws:ec2:{region}::snapshot/{id}",  # AWS leaves the account out of these
        check=_check_snapshot,
        run=lambda ec2, item: ec2.delete_snapshot(SnapshotId=item),
    ),
}
