"""Small dependency-free retry helper for transient provider failures."""

from __future__ import annotations

import time
import threading
import urllib.error
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import re
from typing import Callable, TypeVar


T = TypeVar("T")
DEFAULT_RATE_LIMIT_DELAY = 60.0


class RetryCancelled(RuntimeError):
    """Raised when a caller cancels a retryable provider operation."""


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 408 or exc.code == 429 or 500 <= exc.code < 600
    return isinstance(exc, urllib.error.URLError)


def _error_body(exc: urllib.error.HTTPError) -> str:
    """Read an HTTP error body without permanently consuming its stream."""
    stream = getattr(exc, "fp", None)
    position: int | None = None
    if stream is not None and hasattr(stream, "tell"):
        try:
            position = stream.tell()
        except (OSError, ValueError):
            position = None
    try:
        raw = exc.read()
        return raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    except (OSError, ValueError):
        return ""
    finally:
        if stream is not None and position is not None and hasattr(stream, "seek"):
            try:
                stream.seek(position)
            except (OSError, ValueError):
                pass


def retry_delay(exc: BaseException, attempt: int, base_delay: float = 0.5, default_rate_limit_delay: float = DEFAULT_RATE_LIMIT_DELAY) -> float:
    """Return the provider-requested wait, falling back to exponential backoff."""
    fallback = max(0.0, float(base_delay)) * (2 ** max(0, attempt))
    if not isinstance(exc, urllib.error.HTTPError) or exc.code != 429:
        return fallback

    headers = getattr(exc, "headers", None)
    retry_after = headers.get("Retry-After") if headers is not None else None
    if retry_after:
        try:
            return max(0.0, float(retry_after))
        except (TypeError, ValueError):
            try:
                target = parsedate_to_datetime(str(retry_after))
                if target.tzinfo is None:
                    target = target.replace(tzinfo=timezone.utc)
                return max(0.0, (target - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass

    body = _error_body(exc)
    try:
        parsed = json.loads(body)
        encoded = json.dumps(parsed, ensure_ascii=False)
    except (json.JSONDecodeError, TypeError):
        encoded = body
    match = re.search(r"(?:retryDelay|retry_after|retryAfter)\"?\s*[:=]\s*\"?([0-9]+(?:\.[0-9]+)?)s?", encoded, re.IGNORECASE)
    if match:
        return max(0.0, float(match.group(1)))
    # Some Gemini quota responses omit both Retry-After and retryDelay. A
    # short exponential retry only burns the remaining quota immediately;
    # wait at least one rate-limit window before asking again.
    return max(fallback, max(0.0, float(default_rate_limit_delay)) * (2 ** max(0, attempt)))


def with_retry(operation: Callable[[], T], attempts: int = 2, base_delay: float = 0.5,
               sleep: Callable[[float], None] = time.sleep,
               default_rate_limit_delay: float = DEFAULT_RATE_LIMIT_DELAY,
               cancel_event: threading.Event | None = None) -> T:
    """Run an operation and retry only network/rate-limit/server failures."""
    attempts = max(0, int(attempts))
    for attempt in range(attempts + 1):
        if cancel_event is not None and cancel_event.is_set():
            raise RetryCancelled()
        try:
            return operation()
        except Exception as exc:
            if attempt >= attempts or not is_transient(exc):
                raise
            delay = retry_delay(exc, attempt, base_delay, default_rate_limit_delay)
            if cancel_event is not None:
                if cancel_event.wait(delay):
                    raise RetryCancelled()
            else:
                sleep(delay)
    raise RuntimeError("retry operation did not return")  # pragma: no cover
