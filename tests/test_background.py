import time
import unittest

from core.background import BackgroundTaskManager


class BackgroundTests(unittest.TestCase):
    def test_task_lifecycle_is_observable(self):
        manager = BackgroundTaskManager(1)
        try:
            task_id = manager.submit(lambda: "ok")
            for _ in range(20):
                if manager.get(task_id).status == "completed":
                    break
                time.sleep(0.01)
            task = manager.get(task_id)
            self.assertEqual(task.status, "completed")
            self.assertEqual(task.result, "ok")
        finally:
            manager.shutdown()

    def test_submit_after_shutdown_is_rejected(self):
        manager = BackgroundTaskManager(1)
        manager.shutdown()
        with self.assertRaisesRegex(RuntimeError, "kapalı"):
            manager.submit(lambda: "never")

    def test_shutdown_is_idempotent(self):
        manager = BackgroundTaskManager(1)
        manager.shutdown()
        manager.shutdown()


if __name__ == "__main__":
    unittest.main()
