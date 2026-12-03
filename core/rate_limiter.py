"""Small process-local request rate limiter for provider calls."""

from __future__ import annotations

import threading
import time

from .retry import RetryCancelled


class RateLimiter:
    """Enforce a minimum interval between requests across provider threads."""

    def __init__(self, min_interval: float = 0.0, clock=time.monotonic, sleep=time.sleep) -> None:
        self.min_interval = max(0.0, float(min_interval))
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._last_request: float | None = None

    def wait(self, cancel_event: threading.Event | None = None) -> None:
        if self.min_interval <= 0:
            return
        with self._lock:
            now = self._clock()
            if self._last_request is not None:
                delay = self.min_interval - (now - self._last_request)
                if delay > 0:
                    if cancel_event is not None:
                        if cancel_event.wait(delay):
                            raise RetryCancelled()
                    else:
                        self._sleep(delay)
            self._last_request = self._clock()
