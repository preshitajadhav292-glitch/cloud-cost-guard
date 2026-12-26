"""Runs the API and the scan worker side by side, for a free host that gives us one container.

Start with: python -m app.together

They stay two programs, as everywhere else. If one of them ends, the other is stopped too, and
the host starts a fresh container. What they print goes to the host and to Grafana.
"""

import os
import signal
import subprocess
import sys
import threading

from app import logs

PORT = os.environ.get("PORT", "8000")
PROGRAMS = {
    "api": ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", PORT, "--no-access-log"],
    "scan-worker": ["app.workers.scan"],
}


def main() -> int:
    grafana = logs.sender()
    running = {
        name: subprocess.Popen(
            [sys.executable, "-m", *command],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        for name, command in PROGRAMS.items()
    }

    def stop(*_) -> None:
        for program in running.values():
            program.terminate()  # both finish what they are doing first

    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, stop)

    def pass_on(name: str) -> None:
        for line in running[name].stdout:
            print(line, end="", flush=True)
            if grafana and line.strip():
                grafana.add(name, line.rstrip())

    readers = [threading.Thread(target=pass_on, args=[name]) for name in running]
    for reader in readers:
        reader.start()

    os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOWAIT)  # until the first one ends
    stop()
    for reader in readers:
        reader.join()
    if grafana:
        grafana.flush()
    return max(abs(program.wait()) for program in running.values())


if __name__ == "__main__":
    sys.exit(main())
