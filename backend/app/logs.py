"""How our programs write their logs, and how the live app sends them to Grafana."""

import json
import logging
import os
import queue
import threading
import time
import urllib.parse
import urllib.request

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def set_up() -> None:
    """The level comes first in each line, so that problems are easy to find."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("botocore").setLevel(logging.WARNING)


class Sender:
    """Sends log lines to Grafana Cloud, which keeps them in Loki.

    Losing Grafana must never slow down or stop the app, so lines are dropped when it does not
    answer. Our host shows every line too.
    """

    BATCH = 500
    EVERY = 5  # seconds

    def __init__(self, address: str, headers: str) -> None:
        self.url = f"{address.rstrip('/')}/v1/logs"
        # The standard format is "Name=value,Name=value", with special characters written as %20.
        pairs = (pair.partition("=") for pair in headers.split(",") if pair)
        self.headers = {name.strip(): urllib.parse.unquote(value) for name, _, value in pairs}
        self.waiting: queue.Queue[dict] = queue.Queue(maxsize=5000)
        self.levels: dict[str, str] = {}
        threading.Thread(target=self._work, daemon=True).start()

    def add(self, program: str, line: str) -> None:
        first = line.split(" ", 1)[0].rstrip(":")
        if first == "Traceback":  # a program that crashed
            first = "ERROR"
        # The lines of an error report have no level of their own, so they keep the last one.
        level = first if first in LEVELS else self.levels.get(program, "INFO")
        self.levels[program] = level
        record = {
            "timeUnixNano": str(time.time_ns()),
            "severityText": level,
            "body": {"stringValue": line},
            "attributes": [{"key": "program", "value": {"stringValue": program}}],
        }
        try:
            self.waiting.put_nowait(record)
        except queue.Full:
            pass

    def flush(self) -> None:
        records = []
        while len(records) < self.BATCH and not self.waiting.empty():
            records.append(self.waiting.get_nowait())
        if not records:
            return
        name = {"key": "service.name", "value": {"stringValue": "cloud-cost-guard"}}
        logs = {"resource": {"attributes": [name]}, "scopeLogs": [{"logRecords": records}]}
        request = urllib.request.Request(
            self.url,
            data=json.dumps({"resourceLogs": [logs]}).encode(),
            headers={"Content-Type": "application/json", **self.headers},
        )
        try:
            urllib.request.urlopen(request, timeout=10).close()
        except OSError as error:
            print(f"WARNING logs {len(records)} lines did not reach Grafana: {error}", flush=True)

    def _work(self) -> None:
        while True:
            time.sleep(self.EVERY)
            self.flush()


def sender() -> Sender | None:
    """Grafana's own set-up page gives these two values. Without them, nothing is sent."""
    address = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    return Sender(address, os.environ.get("OTEL_EXPORTER_OTLP_HEADERS", "")) if address else None
