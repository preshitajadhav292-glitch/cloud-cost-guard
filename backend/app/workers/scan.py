"""Does the scans, one at a time, and sends the alert emails that follow from them.

Start with: python -m app.workers.scan
"""

import logging
import time
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from app.database import new_session
from app.models import AwsConnection, Scan
from app.scanner.queue import queue_daily_scans, retry_stuck_scans, take_next_scan
from app.scanner.run import run_scan
from app.services.alerts import prepare_alert, send_next_alert

log = logging.getLogger("scan-worker")

WAIT_SECONDS = 2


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
        except Exception:  # one broken scan must not stop the others
            log.exception("Scan %s failed", scan_id)
            db.rollback()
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
        prepare_alert(db, db.get(AwsConnection, connection_id).user_id)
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
    log.info("Waiting for scans")
    while True:
        try:
            if not do_next_jobs():
                time.sleep(WAIT_SECONDS)
        except OperationalError:
            log.warning("The database is not answering, trying again")
            time.sleep(WAIT_SECONDS)
        except Exception:
            log.exception("Something went wrong, trying again")
            time.sleep(WAIT_SECONDS)


if __name__ == "__main__":
    main()
