"""
logger.py
---------
One shared logger for the whole project. Writes to both console and a
rotating file under logs/, formatted the way the spec's sample log shows
(e.g. "04-Jul-2026 10:00  Connected Gmail").
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config import app

_LOG_FORMAT = "%(asctime)s  %(message)s"
_DATE_FORMAT = "%d-%b-%Y %H:%M"


def get_logger(name: str = "ticket_automation") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        # Already configured (e.g. re-imported) — don't add duplicate handlers.
        return logger

    logger.setLevel(logging.INFO)

    app.log_dir.mkdir(parents=True, exist_ok=True)
    log_file: Path = app.log_dir / "automation.log"

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    file_handler = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=5)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger
