"""Does approved cleanups, one at a time. It has its own AWS keys, which the scanner never sees.

Start with: python -m app.workers.cleanup
"""

import logging

from app.cleanup.run import (
    check_next_role,
    give_up_on_stuck_cleanups,
    run_cleanup,
    take_next_cleanup,
)
from app.database import new_session
from app.workers import stop

log = logging.getLogger("cleanup-worker")

WAIT_SECONDS = 2


def work_once() -> bool:
    """Returns False when there was nothing to do."""
    with new_session() as db:
        give_up_on_stuck_cleanups(db)
        checked = check_next_role(db)
        cleanup = take_next_cleanup(db)
        if cleanup:
            run_cleanup(db, cleanup)
            log.info("Cleanup %s: %s", cleanup.id, cleanup.status)
        return checked or bool(cleanup)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("botocore").setLevel(logging.WARNING)
    stop.listen()
    log.info("Waiting for approved cleanups")
    while not stop.asked.is_set():  # a cleanup that has started is always finished first
        try:
            if not work_once():
                stop.asked.wait(WAIT_SECONDS)
        except Exception:
            log.exception("Something went wrong, trying again")
            stop.asked.wait(WAIT_SECONDS)
    log.info("Stopped")


if __name__ == "__main__":
    main()
