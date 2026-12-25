"""Queues one scan for every connected account. Kubernetes will run this at 2:00 AM India time."""

from app.database import new_session
from app.scanner.queue import queue_daily_scans

if __name__ == "__main__":
    with new_session() as db:
        print(f"Queued {queue_daily_scans(db)} scans")
