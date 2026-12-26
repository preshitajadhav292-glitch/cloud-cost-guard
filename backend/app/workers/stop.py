"""Stopping politely. Docker and Kubernetes ask first (SIGTERM), and pull the plug a bit later."""

import signal
from threading import Event

asked = Event()


class Interrupted(Exception):
    """Raised between two steps of a scan, never in the middle of one."""


def listen() -> None:
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: asked.set())


def check() -> None:
    if asked.is_set():
        raise Interrupted
