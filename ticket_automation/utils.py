"""
utils.py
--------
Small shared helpers used across modules: JSON state persistence
(for tracking processed email IDs and the ticket counter) and a
generic retry decorator for flaky network calls.
"""

from __future__ import annotations

import json
import time
from functools import wraps
from pathlib import Path
from typing import Any, Callable, TypeVar

from logger import get_logger

log = get_logger(__name__)

T = TypeVar("T")


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        log.warning(f"Could not read state file {path}: {exc}. Using default.")
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    tmp_path.replace(path)


def retry_with_backoff(
    max_retries: int = 3,
    backoff_seconds: int = 30,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """
    Decorator that retries the wrapped function on failure, sleeping
    `backoff_seconds` between attempts. Re-raises the last exception
    if every attempt fails, so the caller can decide what to do
    (e.g. write to the Failed Emails sheet).
    """

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            last_exc: BaseException | None = None
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:  # noqa: PERF203
                    last_exc = exc
                    log.warning(
                        f"{func.__name__} failed (attempt {attempt}/{max_retries}): {exc}"
                    )
                    if attempt < max_retries:
                        time.sleep(backoff_seconds)
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator
