import tempfile
import unittest
from pathlib import Path

from core.task_plan import TaskPlanStore
from core.decision import DecisionEngine


class TaskPlanTests(unittest.TestCase):
    def test_plan_is_deterministic_for_selected_tools_and_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            decision = DecisionEngine().analyze("projeyi incele, TODO bul ve testleri çalıştır")
            plan = TaskPlanStore.from_decision("session", "istek", decision)
            store = TaskPlanStore(Path(directory))
            store.save(plan)
            loaded = store.load()
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.request, "istek")
            self.assertEqual(loaded.steps[0].status, "pending")
            loaded.update_step(loaded.steps[0].id, "completed")
            recovery = loaded.replan_after_failure("read_file", "dosya yok")
            self.assertTrue(recovery.id.startswith("recovery-"))
            self.assertGreaterEqual(len(loaded.steps), len(plan.steps) + 1)
            loaded.finish(True)
            store.save(loaded)
            self.assertEqual(store.load().status, "completed")

    def test_corrupt_plan_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "task_plan.json"
            path.write_text("not-json", encoding="utf-8")
            self.assertIsNone(TaskPlanStore(Path(directory)).load())


if __name__ == "__main__":
    unittest.main()
