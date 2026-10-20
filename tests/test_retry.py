import unittest
from urllib.error import HTTPError
from io import BytesIO

from core.retry import with_retry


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


if __name__ == "__main__":
    unittest.main()
