"""AWS list prices, kept in our database for a week.

The price list is the same for everyone, so any connected account can be used to ask for it.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import boto3
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.aws.access import AWS_CONFIG, HOME_REGION
from app.models import PriceCache

MAX_AGE = timedelta(days=7)


def _question(item: str) -> tuple[dict, str]:
    """What to ask AWS for, and the usage type that the right answer ends with."""
    kind, _, rest = item.partition(":")
    if kind == "ec2":
        instance_type, _, operation = rest.partition(":")
        return {
            "instanceType": instance_type,
            "operation": operation,
            "tenancy": "Shared",
            "capacitystatus": "Used",
        }, rf"BoxUsage:{re.escape(instance_type)}"
    if kind == "ebs":
        # The usage type has no name for magnetic disks, and calls io1 "piops".
        # Matching the whole ending leaves out multi-zone and other special prices.
        ending = {"standard": "", "io1": r"\.piops"}.get(rest, rf"\.{re.escape(rest)}")
        return {"productFamily": "Storage", "volumeApiName": rest}, rf"EBS:VolumeUsage{ending}"
    return {"productFamily": "Storage Snapshot"}, "EBS:SnapshotUsage"


def _fetch(aws: boto3.Session, region: str, item: str) -> Decimal | None:
    filters, usage_type = _question(item)
    pages = (
        aws.client("pricing", region_name=HOME_REGION, config=AWS_CONFIG)
        .get_paginator("get_products")
        .paginate(
            ServiceCode="AmazonEC2",
            Filters=[
                {"Type": "TERM_MATCH", "Field": field, "Value": value}
                for field, value in {"regionCode": region, **filters}.items()
            ],
        )
    )
    for page in pages:
        for product in map(json.loads, page["PriceList"]):
            # In every region but the first, a short code comes before the usage type: "APS3-".
            if not re.fullmatch(
                rf"(\w+-)?{usage_type}", product["product"]["attributes"]["usagetype"]
            ):
                continue
            for term in product["terms"].get("OnDemand", {}).values():
                for dimension in term["priceDimensions"].values():
                    return Decimal(dimension["pricePerUnit"]["USD"])
    return None


def get_price(db: Session, aws: boto3.Session, region: str, item: str) -> Decimal | None:
    cached = db.get(PriceCache, (region, item), populate_existing=True)
    if cached and cached.fetched_at > datetime.now(UTC) - MAX_AGE:
        return cached.usd
    usd = _fetch(aws, region, item)
    if usd is None:
        return None
    row = {"usd": usd, "fetched_at": datetime.now(UTC)}
    db.execute(
        insert(PriceCache)
        .values(region=region, item=item, **row)
        .on_conflict_do_update(index_elements=["region", "item"], set_=row)
    )
    db.commit()
    return usd
