"""Does the scans, one at a time, and sends the alert emails that follow from them.

Start with: python -m app.workers.scan
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from app.database import new_session
from app.models import AwsConnection, Scan
from app.scanner.queue import (
    put_back,
    queue_daily_scans,
    retry_stuck_scans,
    take_next_scan,
    try_again_later,
)
from app.scanner.run import run_scan
from app.services.alerts import prepare_alert, send_next_alert
from app.services.forget import tidy_up
from app.workers import stop

log = logging.getLogger("scan-worker")

WAIT_SECONDS = 2
TIDY_UP_EVERY = timedelta(hours=1)


def work_once() -> bool:
    """Do one scan. Returns False when there was nothing to do."""
    with new_session() as db:
        retry_stuck_scans(db)
        scan = take_next_scan(db)
        if not scan:
            return False
        scan_id, connection_id = scan.id, scan.connection_id
        log.info("Scan %s started", scan_id)
        try:
            run_scan(db, scan)
            log.info("Scan %s finished: %s", scan_id, scan.status)
        except stop.Interrupted:
            db.rollback()
            put_back(db, scan_id)
            log.info("Scan %s put back, because we are stopping", scan_id)
            return False
        except Exception:  # one broken scan must not stop the others
            log.exception("Scan %s failed", scan_id)
            db.rollback()
            if try_again_later(db, scan_id):
                return True
            db.execute(
                update(Scan)
                .where(Scan.id == scan_id)
                .values(status="failed", finished_at=datetime.now(UTC))
            )
            db.execute(
                update(AwsConnection)
                .where(AwsConnection.id == connection_id, AwsConnection.status == "pending")
                .values(status="failed", last_error="We could not reach AWS. Please try again.")
            )
            db.commit()
        connection = db.get(AwsConnection, connection_id, populate_existing=True)
        if connection:  # gone if its owner deleted their account during the scan
            prepare_alert(db, connection.user_id)
        return True


def do_next_jobs() -> bool:
    """Returns False when there was nothing to do."""
    with new_session() as db:
        queue_daily_scans(db)
    scanned = work_once()
    with new_session() as db:
        return send_next_alert(db) or scanned


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("botocore").setLevel(logging.WARNING)
    stop.listen()
    log.info("Waiting for scans")
    next_tidy_up = datetime.now(UTC)
    while not stop.asked.is_set():
        try:
            if datetime.now(UTC) >= next_tidy_up:
                with new_session() as db:
                    tidy_up(db)
                next_tidy_up = datetime.now(UTC) + TIDY_UP_EVERY
            if not do_next_jobs():
                stop.asked.wait(WAIT_SECONDS)
        except OperationalError:
            log.warning("The database is not answering, trying again")
            stop.asked.wait(WAIT_SECONDS)
        except Exception:
            log.exception("Something went wrong, trying again")
            stop.asked.wait(WAIT_SECONDS)
    log.info("Stopped")


if __name__ == "__main__":
    main()
