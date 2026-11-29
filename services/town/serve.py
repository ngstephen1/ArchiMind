"""Run the Town API and its durable Postgres queue worker in one container."""

import os
import signal
import subprocess
import sys
import time

from archimind.town.service import initialize


def main() -> int:
    initialize()
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "archimind.town.api:app",
            "--host",
            "0.0.0.0",
            "--port",
            os.environ.get("PORT", "8080"),
        ]
    )
    worker = subprocess.Popen([sys.executable, "-m", "archimind.town.worker"])

    def stop(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    try:
        while api.poll() is None and worker.poll() is None:
            time.sleep(1)
        return 1
    finally:
        for process in (api, worker):
            if process.poll() is None:
                process.terminate()
        for process in (api, worker):
            process.wait(timeout=8)


if __name__ == "__main__":
    raise SystemExit(main())
