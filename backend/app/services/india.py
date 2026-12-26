"""Days and times in India, which has one time zone and never changes its clocks."""

from datetime import date, datetime, timedelta, timezone

INDIA = timezone(timedelta(hours=5, minutes=30))
DAILY_SCAN_HOUR = 2


def now() -> datetime:
    return datetime.now(INDIA)


def today() -> date:
    return now().date()


def last_daily_scan_time() -> datetime:
    """The most recent 2:00 AM."""
    current = now()
    two_am = current.replace(hour=DAILY_SCAN_HOUR, minute=0, second=0, microsecond=0)
    return two_am if current >= two_am else two_am - timedelta(days=1)
