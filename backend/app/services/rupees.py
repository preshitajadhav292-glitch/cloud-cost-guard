import json
import logging
import urllib.request
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import FxRate

log = logging.getLogger(__name__)

RATE_URL = "https://api.frankfurter.dev/v1/latest?base=USD&symbols=INR"


def latest_rate(db: Session) -> FxRate:
    return db.scalars(select(FxRate).order_by(FxRate.rate_date.desc()).limit(1)).one()


def refresh_rate(db: Session) -> None:
    """Fetch today's rate. If that fails, the last known rate stays in use."""
    if latest_rate(db).rate_date >= datetime.now(UTC).date():
        return
    try:
        request = urllib.request.Request(RATE_URL, headers={"User-Agent": "cloud-cost-guard"})
        with urllib.request.urlopen(request, timeout=5) as response:
            answer = json.load(response)
        row = {"usd_to_inr": Decimal(str(answer["rates"]["INR"])), "source": "frankfurter.dev"}
        rate_date = date.fromisoformat(answer["date"])
    except (OSError, ValueError, KeyError):
        log.warning("Could not fetch the exchange rate, keeping the last one")
        return
    db.execute(
        insert(FxRate)
        .values(rate_date=rate_date, **row)
        .on_conflict_do_update(index_elements=["rate_date"], set_=row)
    )
    db.commit()


def format_rupees(amount: int) -> str:
    """Indian commas: ₹1,23,456."""
    digits = str(amount)
    start, end = digits[:-3], digits[-3:]
    pairs = []
    while start:
        pairs.insert(0, start[-2:])
        start = start[:-2]
    return "₹" + ",".join([*pairs, end])


def to_rupees(usd: Decimal | str, rate: FxRate) -> int:
    return round(Decimal(usd) * rate.usd_to_inr)
