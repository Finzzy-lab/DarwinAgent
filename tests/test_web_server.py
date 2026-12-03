import unittest
import threading
import time
from unittest.mock import Mock

from core.event_bus import EventBus
from web.server import WebServer


class WebServerLifecycleTests(unittest.TestCase):
    def test_stop_releases_pending_approval_requests(self):
        server = WebServer(Mock(), EventBus("test"), lambda _: None)
        result = []
        waiter = threading.Thread(
            target=lambda: result.append(server.approvals.request("write file")),
        )
        waiter.start()
        deadline = time.monotonic() + 2
        while not server.approvals._pending and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(server.approvals._pending)

        server.stop()
        waiter.join(timeout=1)
        self.assertFalse(waiter.is_alive())
        self.assertEqual(result, [False])

    def test_interrupt_cancels_queued_future_before_runtime_call(self):
        runtime = Mock()
        server = WebServer(runtime, EventBus("test"), lambda _: None)
        future = Mock(done=lambda: False, cancel=lambda: True)
        server._active_future = future

        self.assertTrue(server.interrupt())
        runtime.cancel_task.assert_not_called()

    def test_stop_is_idempotent_and_cancels_active_runtime(self):
        runtime = Mock()
        server = WebServer(runtime, EventBus("test"), lambda _: None)
        active = Mock(done=lambda: False)
        server._active_future = active

        server.stop()
        server.stop()

        runtime.cancel_task.assert_called_once_with()

    def test_context_manager_stops_server(self):
        runtime = Mock()
        server = WebServer(runtime, EventBus("test"), lambda _: None)
        with server:
            self.assertIsNotNone(server)
        self.assertIsNone(server._thread)


if __name__ == "__main__":
    unittest.main()
