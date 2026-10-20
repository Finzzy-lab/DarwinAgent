"""Small dependency-free retry helper for transient provider failures."""

from __future__ import annotations

import time
import urllib.error
from typing import Callable, TypeVar


T = TypeVar("T")


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 408 or exc.code == 429 or 500 <= exc.code < 600
    return isinstance(exc, urllib.error.URLError)


def with_retry(operation: Callable[[], T], attempts: int = 2, base_delay: float = 0.5, sleep: Callable[[float], None] = time.sleep) -> T:
    """Run an operation and retry only network/rate-limit/server failures."""
    attempts = max(0, int(attempts))
    for attempt in range(attempts + 1):
        try:
            return operation()
        except Exception as exc:
            if attempt >= attempts or not is_transient(exc):
                raise
            sleep(base_delay * (2 ** attempt))
    raise RuntimeError("retry operation did not return")  # pragma: no cover
