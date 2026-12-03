import unittest
import threading
from urllib.error import HTTPError
from io import BytesIO

from core.retry import RetryCancelled, retry_delay, with_retry


class RetryTests(unittest.TestCase):
    def test_retries_transient_error_with_backoff(self):
        calls = []
        delays = []

        def operation():
            calls.append(1)
            if len(calls) < 3:
                raise HTTPError("https://example.test", 503, "busy", {}, BytesIO(b""))
            return "ok"

        self.assertEqual(with_retry(operation, attempts=2, base_delay=0.25, sleep=delays.append), "ok")
        self.assertEqual(len(calls), 3)
        self.assertEqual(delays, [0.25, 0.5])

    def test_does_not_retry_authentication_error(self):
        calls = []

        def operation():
            calls.append(1)
            raise HTTPError("https://example.test", 401, "unauthorized", {}, BytesIO(b""))

        with self.assertRaises(HTTPError):
            with_retry(operation, attempts=2, sleep=lambda _: None)
        self.assertEqual(len(calls), 1)

    def test_rate_limit_honours_retry_after_header(self):
        error = HTTPError("https://example.test", 429, "rate limited", {"Retry-After": "7"}, BytesIO(b""))
        self.assertEqual(retry_delay(error, 0), 7.0)

    def test_rate_limit_honours_provider_retry_delay_body(self):
        error = HTTPError(
            "https://example.test", 429, "rate limited", {},
            BytesIO(b'{"error":{"details":[{"retryDelay":"3.5s"}]}}'),
        )
        self.assertEqual(retry_delay(error, 0), 3.5)

    def test_rate_limit_without_provider_delay_waits_for_a_window(self):
        error = HTTPError("https://example.test", 429, "quota exceeded", {}, BytesIO(b'{"error":{"code":429}}'))
        self.assertEqual(retry_delay(error, 0), 60.0)

    def test_rate_limit_waits_then_retries(self):
        calls, delays = [], []

        def operation():
            calls.append(1)
            if len(calls) == 1:
                raise HTTPError("https://example.test", 429, "rate limited", {"Retry-After": "4"}, BytesIO(b""))
            return "ok"

        self.assertEqual(with_retry(operation, attempts=1, sleep=delays.append), "ok")
        self.assertEqual(delays, [4.0])

    def test_retry_wait_can_be_cancelled(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(RetryCancelled):
            with_retry(lambda: "never", attempts=1, cancel_event=event)


if __name__ == "__main__":
    unittest.main()
