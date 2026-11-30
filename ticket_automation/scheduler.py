"""
scheduler.py
------------
The spec calls for Windows Task Scheduler to run main.py every 5
minutes (see README.md for the exact setup steps). This file is an
OPTIONAL alternative for local testing / non-Windows environments:
a simple in-process loop that calls run_once() on an interval, so
you can run `python scheduler.py` and leave it running instead of
configuring an OS-level scheduler.
"""

from __future__ import annotations

import time

from config import app
from logger import get_logger
from main import run_once

log = get_logger(__name__)


def run_forever() -> None:
    log.info(f"Starting polling loop (every {app.poll_interval_seconds}s). Ctrl+C to stop.")
    try:
        while True:
            run_once()
            time.sleep(app.poll_interval_seconds)
    except KeyboardInterrupt:
        log.info("Polling loop stopped by user")


if __name__ == "__main__":
    run_forever()
