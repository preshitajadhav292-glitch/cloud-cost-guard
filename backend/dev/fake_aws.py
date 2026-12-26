"""A pretend AWS with sample waste in it, so you can try the scanner without an AWS account.

It runs on your laptop only and costs nothing. The sample account is 123456789012.
"""

import signal
from datetime import UTC, datetime, timedelta

import boto3
import jwt
from moto.ec2.models import ec2_backends
from moto.server import ThreadedMotoServer
from moto.sts.exceptions import STSClientError
from moto.sts.responses import TokenResponse
from sqlalchemy.dialects.postgresql import insert

from app.database import new_session
from app.models import PriceCache

ACCOUNT = "123456789012"
MUMBAI = "ap-south-1"

# Real AWS list prices for Mumbai on 24 December 2026, in dollars.
# The pretend AWS has no price list, so these go straight into our price table.
PRICES = {
    "ec2:t3.medium:RunInstances": "0.0448",
    "ec2:t3.small:RunInstances": "0.0224",
    "ec2:t3.micro:RunInstances": "0.0112",
    "ebs:gp3": "0.0912",
    "snapshot": "0.05",
}


def check_codes() -> None:
    """The pretend AWS lets anyone in. Make it look at the code in the pass, as the real one does."""
    real_answer = TokenResponse.assume_role_with_web_identity

    def answer(self):
        # It has no public key to check against, so unlike the real AWS it skips the signature.
        found = jwt.decode(self._get_param("WebIdentityToken"), options={"verify_signature": False})
        if not found["sub"].startswith("ccg-"):
            raise STSClientError("AccessDenied", "This role needs a different code")
        return real_answer(self)

    TokenResponse.assume_role_with_web_identity = answer


def name_tag(kind: str, name: str) -> list[dict]:
    return [{"ResourceType": kind, "Tags": [{"Key": "Name", "Value": name}]}]


def add_server(ec2, cloudwatch, name: str, instance_type: str, average: float, peak: float) -> None:
    server = ec2.run_instances(
        ImageId="ami-12345678",
        InstanceType=instance_type,
        MinCount=1,
        MaxCount=1,
        TagSpecifications=name_tag("instance", name),
    )["Instances"][0]
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    low = (average * 4 - peak) / 3  # with three low readings and one peak, the average fits
    cloudwatch.put_metric_data(
        Namespace="AWS/EC2",
        MetricData=[
            {
                "MetricName": "CPUUtilization",
                "Dimensions": [{"Name": "InstanceId", "Value": server["InstanceId"]}],
                "Timestamp": today - timedelta(days=day) + timedelta(hours=hour),
                "Value": cpu,
            }
            for day in range(1, 15)
            for hour, cpu in ((3, low), (9, low), (15, peak), (21, low))
        ],
    )


def add_sample_waste(aws: dict) -> None:
    ec2 = boto3.client("ec2", region_name=MUMBAI, **aws)
    cloudwatch = boto3.client("cloudwatch", region_name=MUMBAI, **aws)
    add_server(ec2, cloudwatch, "hackathon-server", "t3.medium", average=2, peak=5)
    add_server(ec2, cloudwatch, "college-website", "t3.small", average=12, peak=31)
    add_server(ec2, cloudwatch, "busy-api", "t3.medium", average=45, peak=88)  # not waste

    ec2.create_volume(
        AvailabilityZone=f"{MUMBAI}a",
        Size=100,
        VolumeType="gp3",
        TagSpecifications=name_tag("volume", "old-project-data"),
    )
    ec2.allocate_address(Domain="vpc", TagSpecifications=name_tag("elastic-ip", "demo-ip"))

    # A snapshot needs a disk. The disk is deleted afterwards and the snapshot stays behind.
    disk = ec2.create_volume(AvailabilityZone=f"{MUMBAI}a", Size=40)["VolumeId"]
    snapshot = ec2.create_snapshot(
        VolumeId=disk, TagSpecifications=name_tag("snapshot", "before-upgrade")
    )["SnapshotId"]
    ec2.delete_volume(VolumeId=disk)
    stored = ec2_backends[ACCOUNT][MUMBAI].snapshots[snapshot]
    stored.start_time = datetime.now(UTC) - timedelta(days=75)


def add_prices() -> None:
    with new_session() as db:
        for item, usd in PRICES.items():
            row = {"usd": usd, "fetched_at": datetime.now(UTC)}
            db.execute(
                insert(PriceCache)
                .values(region=MUMBAI, item=item, **row)
                .on_conflict_do_update(index_elements=["region", "item"], set_=row)
            )
        db.commit()


if __name__ == "__main__":
    check_codes()
    server = ThreadedMotoServer(ip_address="0.0.0.0", port=5000)
    server.start()
    add_sample_waste(
        {
            "endpoint_url": "http://localhost:5000",
            "aws_access_key_id": "fake",
            "aws_secret_access_key": "fake",
        }
    )
    add_prices()
    print("The pretend AWS is ready", flush=True)
    signal.sigwait({signal.SIGTERM, signal.SIGINT})
    server.stop()
