"""Runs the API and the scan worker side by side, for a free host that gives us one container.

Start with: python -m app.together

They stay two programs, as everywhere else. If one of them ends, the other is stopped too, and
the host starts a fresh container.
"""

import os
import signal
import subprocess
import sys

PROGRAMS = [
    [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0"]
    + ["--port", os.environ.get("PORT", "8000")],
    [sys.executable, "-m", "app.workers.scan"],
]


def main() -> int:
    running = [subprocess.Popen(program) for program in PROGRAMS]

    def stop(*_) -> None:
        for program in running:
            program.terminate()  # both finish what they are doing first

    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, stop)

    os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOWAIT)  # until the first one ends
    stop()
    return max(abs(program.wait()) for program in running)


if __name__ == "__main__":
    sys.exit(main())
